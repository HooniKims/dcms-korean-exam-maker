"""Inspect saved HWPX paragraph details, including text inside table cells.

Does not infer physical PDF pages from nested cell coordinates. Unsupported
controls and missing native caches produce REVIEW, never an unqualified PASS.
Use the companion PDF flow check for choice page/column boundaries.
"""
import argparse
import json
import re
from pathlib import Path
from zipfile import ZipFile
from lxml import etree as E
from check_choice_order import one_hangul_tail, utf16_tail
from check_score_wrapping import native_text, HP, HH, NS


def inspect_section(section, header, manifest):
    errors, review, checked = [], [], []
    styles = {p.get('id'): p for p in header.findall('.//hh:paraPr', NS)}
    # Paragraph IDs may repeat across sections. Run this separately per section.
    guides = {str(p['paragraph_id']) for b in manifest.get('blocks', [])
              for p in b['paras'] if p['role'] == 'guide'}
    expected = {str(p['paragraph_id']):p.get('text') for b in manifest.get('blocks', [])
                for p in b['paras'] if p['role'] in ('guide','stem','choice','passage')}
    seen=set()
    for p in section.iter(HP+'p'):
        pid = p.get('id')
        if pid in expected:seen.add(pid)
        try:
            text = native_text(p)
        except ValueError as exc:
            review.append(f'{pid}: {exc}; inspect this object in Hancom/PDF')
            continue
        if expected.get(pid) is not None:
            normalize=lambda v:re.sub(r'\s+','',v.replace('\0',''))
            if normalize(text)!=normalize(expected[pid]):
                errors.append(f'{pid}: stale manifest text differs from saved paragraph')
        if not text.replace('\0', '').strip():
            continue
        lines = p.findall('./hp:linesegarray/hp:lineseg', NS)
        # Meaningful line endings in verse/code and legitimate single-word cells
        # are review findings, not instructions to compress the source material.
        if not lines:
            review.append(f'{pid}: native line layout missing')
        elif len(lines)>1:
            try:
                pos = int(lines[-1].get('textpos'))
                if not 0 <= pos < len(text.encode('utf-16-le'))//2:
                    raise ValueError('native offset outside paragraph')
                tail = utf16_tail(text, pos)
                if one_hangul_tail(tail):
                    review.append(f'{pid}: one-Hangul final line {tail!r}; confirm accidental wrap')
            except (ValueError, UnicodeError, TypeError) as exc:
                review.append(f'{pid}: invalid native offset: {exc}')
        checked.append(pid)
        if pid not in guides or p.getparent() is not section:
            continue
        next_p = p.getnext()
        if next_p is None or next_p.tag != HP+'p':
            review.append(f'{pid}: cannot inspect following guide content')
            continue
        try:
            next_text = native_text(next_p)
        except ValueError:
            review.append(f'{pid}: following content needs native inspection')
            continue
        has_object = bool(next_p.findall('.//hp:tbl', NS))
        if not next_text.replace('\0', '').strip() and not has_object:
            errors.append(f'{pid}: empty paragraph immediately after guide')
        # A guide's next spacing and the following paragraph's previous spacing
        # can stack. Report actual values, not a universal point threshold.
        pairs = []
        for node, field in ((p, 'next'), (next_p, 'prev')):
            style = styles.get(node.get('paraPrIDRef'))
            values = [] if style is None else style.findall('.//{http://www.hancom.co.kr/hwpml/2011/core}'+field)
            pairs.append(any(float(v.get('value','0'))>0 for v in values))
        if all(pairs):
            review.append(f'{pid}: guide-after and following-before spacing both positive; inspect combined gap')
    for pid in sorted(set(expected)-seen):
        errors.append(f'{pid}: manifest paragraph missing from saved section')
    return {'errors': errors, 'review': review, 'checked_paragraphs': checked}


def pdf_rows(document):
    """Plain text in physical two-column reading order; ambiguous text is REVIEW."""
    result=[]
    for page_no,page in enumerate(document,1):
        groups={}
        for block in page.get_text('rawdict')['blocks']:
            for line in block.get('lines',[]):
                for span in line['spans']:
                    for ch in span['chars']:
                        x,y=ch['origin']; col=0 if x<page.rect.width/2 else 1
                        key=(col,round(y,1))
                        groups.setdefault(key,[]).append(ch)
        for (col,y),chars in sorted(groups.items()):
            chars.sort(key=lambda ch:ch['origin'][0])
            visible=[ch for ch in chars if not ch['c'].isspace()]
            if not visible:continue
            result.append({'page':page_no,'column':col,'y':y,'chars':visible,
                           'text':''.join(ch['c'] for ch in visible),
                           'top':min(ch['bbox'][1] for ch in visible),
                           'bottom':max(ch['bbox'][3] for ch in visible)})
    return result


def locate(text, rows):
    target=re.sub(r'\s+','',text)
    if not target:return []
    found=[]
    for start in range(len(rows)):
        value=''
        for end in range(start,len(rows)):
            value+=rows[end]['text']
            if not target.startswith(value):break
            if value==target:
                found.append(rows[start:end+1]);break
    return found


def inspect_pdf(document, manifest):
    errors,review=[],[];rows=pdf_rows(document);located=[];active=[]
    same_page=manifest.get('editorial_profile',{}).get('question_same_page',False)
    def finish():
        pages={r['page'] for _,lines in active for r in lines}
        if same_page and len(pages)>1:
            errors.append('Question and choices cross pages: '+str(active[0][0]))
    for block in manifest.get('blocks',[]):
        for item in block['paras']:
            role=item['role']
            if role not in ('stem','choice','guide','passage'):continue
            if role in ('stem','guide'):
                finish();active=[]
            matches=locate(item['text'],rows)
            if len(matches)!=1:
                review.append(f"{item['paragraph_id']}: PDF text missing/ambiguous; inspect manually")
                continue
            lines=matches[0];located.append((role,item,lines))
            if role in ('stem','choice'):active.append((item['paragraph_id'],lines))
            if role=='choice':
                if len({(r['page'],r['column']) for r in lines})>1:
                    errors.append(f"{item['paragraph_id']}: one choice splits across a column/page")
                first=lines[0]['chars']
                if len(first)>1 and re.match(r'[①-⑳]',first[0]['c']):
                    expected=first[1]['origin'][0]
                    for row in lines[1:]:
                        if abs(row['chars'][0]['origin'][0]-expected)>.8:
                            errors.append(f"{item['paragraph_id']}: choice continuation not aligned to body text")
    finish()
    if not located:
        review.append('No PDF paragraph locations verified')
    profile=manifest.get('editorial_profile',{})
    gap_limit=profile.get('guide_max_ink_gap_pt')
    for (role,item,lines),(next_role,next_item,next_lines) in zip(located,located[1:]):
        if role!='guide':continue
        a,b=lines[-1],next_lines[0]
        if (a['page'],a['column'])!=(b['page'],b['column']):
            errors.append(f"{item['paragraph_id']}: guide separated from following content")
        elif gap_limit is not None and b['top']-a['bottom']>gap_limit:
            errors.append(f"{item['paragraph_id']}: excessive measured gap after guide")
    if gap_limit is None:
        review.append('Guide ink-gap threshold not configured; confirm spacing visually')
    # Only use rectangles confirmed on this exact PDF; do not infer table bounds
    # from a previous exam or a fixed school template coordinate.
    bounds=profile.get('header_bottom_y_pt',{})
    from check_exam_finish import vertical_segments
    for n,page in enumerate(document,1):
        if str(n) not in bounds:
            review.append(f'Page {n}: header bottom not supplied; inspect separator start')
            continue
        segments=vertical_segments(page)
        if not segments:errors.append(f'Page {n}: missing separator')
        elif segments[0][0]<float(bounds[str(n)])-.8:
            errors.append(f'Page {n}: separator intrudes into header area')
    return {'errors':errors,'review':review,'located_paragraph_count':len(located)}


def check(path, manifest, pdf=None):
    errors, review, checked = [], [], []
    with ZipFile(path) as z:
        header = E.fromstring(z.read('Contents/header.xml'))
        sections = sorted(n for n in z.namelist() if re.fullmatch(r'Contents/section\d+\.xml', n))
        for name in sections:
            # Existing manifests have a single section. Never map their IDs onto
            # another section unless a section-specific manifest was supplied.
            local = manifest if name=='Contents/section0.xml' else {'blocks': []}
            result = inspect_section(E.fromstring(z.read(name)), header, local)
            errors.extend(f'{name}: {v}' for v in result['errors'])
            review.extend(f'{name}: {v}' for v in result['review'])
            checked.extend((name, v) for v in result['checked_paragraphs'])
    if not checked:
        review.append('No text paragraphs checked')
    if pdf is None:
        review.append('PDF flow, alignment, guide gap and separator start not checked')
    else:
        import fitz
        with fitz.open(pdf) as doc:
            result=inspect_pdf(doc,manifest)
        errors.extend(result['errors']);review.extend(result['review'])
    return {'status': 'FAIL' if errors else 'REVIEW' if review else 'PASS',
            'errors': errors, 'review': review, 'checked_paragraph_count': len(checked)}


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('hwpx');ap.add_argument('--manifest',required=True);ap.add_argument('--pdf')
    args=ap.parse_args()
    result=check(args.hwpx,json.loads(Path(args.manifest).read_text(encoding='utf-8-sig')),args.pdf)
    print(json.dumps(result,ensure_ascii=False,indent=2))
    raise SystemExit(0 if result['status']=='PASS' else 1)
