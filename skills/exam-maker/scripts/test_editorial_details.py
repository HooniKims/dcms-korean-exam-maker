import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile
from lxml import etree as E
import fitz
from check_editorial_details import inspect_section, inspect_pdf, check, locate
from check_score_wrapping import HP, HH
from test_score_wrapping import paragraph

HC='{http://www.hancom.co.kr/hwpml/2011/core}'


class EditorialDetailsTests(unittest.TestCase):
    def section(self):
        return E.Element(HP+'section'), E.Element(HH+'head')

    def text_p(self,parent,pid,text,starts=(0,)):
        p=E.SubElement(parent,HP+'p',id=pid,paraPrIDRef='0')
        r=E.SubElement(p,HP+'run');E.SubElement(r,HP+'t').text=text
        lines=E.SubElement(p,HP+'linesegarray')
        for pos in starts:E.SubElement(lines,HP+'lineseg',textpos=str(pos))
        return p

    def test_nested_cell_orphan_and_utf16_are_reviewed(self):
        s,h=self.section();p=self.text_p(s,'outer','본문')
        cell=E.SubElement(E.SubElement(p,HP+'run'),HP+'tbl')
        self.text_p(cell,'cell','😀 한다.',(0,4))
        result=inspect_section(s,h,{})
        self.assertIn('cell',result['checked_paragraphs'])
        self.assertTrue(any('cell: one-Hangul' in r for r in result['review']))

    def test_single_character_cell_is_not_orphan(self):
        s,h=self.section();self.text_p(s,'cell','가')
        self.assertEqual(inspect_section(s,h,{})['review'],[])

    def test_stale_or_missing_manifest_paragraph_is_failure(self):
        s,h=self.section();self.text_p(s,'a','새 내용')
        m={'blocks':[{'paras':[{'paragraph_id':'a','role':'choice','text':'옛 내용'},
                              {'paragraph_id':'b','role':'choice','text':'누락'}]}]}
        result=inspect_section(s,h,m)
        self.assertTrue(any('stale manifest' in e for e in result['errors']))
        self.assertTrue(any('missing' in e for e in result['errors']))

    def test_guide_blank_and_stacked_margins(self):
        s,h=self.section();self.text_p(s,'g','안내');self.text_p(s,'n','')
        fmt=E.SubElement(h,HH+'paraPr',id='0')
        for field in ('prev','next'):E.SubElement(fmt,HC+field,value='100')
        m={'blocks':[{'paras':[{'paragraph_id':'g','role':'guide'}]}]}
        result=inspect_section(s,h,m)
        self.assertTrue(result['errors']);self.assertTrue(result['review'])

    def test_guide_followed_by_table_is_not_blank(self):
        s,h=self.section();self.text_p(s,'g','안내');p=self.text_p(s,'n','')
        table=E.SubElement(p.find(HP+'run'),HP+'tbl');self.text_p(table,'t','표')
        m={'blocks':[{'paras':[{'paragraph_id':'g','role':'guide'}]}]}
        self.assertEqual(inspect_section(s,h,m)['errors'],[])

    def test_unsupported_and_missing_cache_do_not_pass(self):
        s,h=self.section();p=self.text_p(s,'x','내용')
        p.remove(p.find(HP+'linesegarray'))
        self.assertTrue(inspect_section(s,h,{})['review'])
        E.SubElement(p.find(HP+'run'),HP+'equation')
        self.assertTrue(inspect_section(s,h,{})['review'])

    def test_check_without_pdf_is_review_not_pass(self):
        s,h=self.section();self.text_p(s,'a','내용')
        with TemporaryDirectory() as td:
            f=Path(td)/'x.hwpx'
            with ZipFile(f,'w') as z:
                z.writestr('Contents/header.xml',E.tostring(h))
                z.writestr('Contents/section0.xml',E.tostring(s))
            self.assertEqual(check(f,{'blocks':[]})['status'],'REVIEW')

    def pdf(self,where,paragraphs,profile=None):
        d=fitz.open();self.addCleanup(d.close)
        for _ in range(max(x[0] for x in where)):d.new_page(width=600,height=800)
        for page_no,x,y,text in where:d[page_no-1].insert_text((x,y),text,fontsize=10)
        for page in d:page.draw_line((300,80),(300,750))
        m={'blocks':[{'paras':[{'role':role,'text':text,'paragraph_id':str(i)}
             for i,(role,text) in enumerate(paragraphs)]}],
           'editorial_profile':{'question_same_page':True,'guide_max_ink_gap_pt':10,
              'header_bottom_y_pt':{str(i+1):80 for i in range(len(d))}}}
        if profile:m['editorial_profile'].update(profile)
        return inspect_pdf(d,m)

    def test_same_page_choices_may_continue_in_next_column(self):
        result=self.pdf([(1,50,100,'Question'),(1,50,730,'A alpha'),(1,330,100,'B beta')],
                        [('stem','Question'),('choice','A alpha'),('choice','B beta')])
        self.assertEqual(result['errors'],[]);self.assertEqual(result['review'],[])

    def test_individual_choice_cannot_split_columns(self):
        result=self.pdf([(1,50,100,'Question'),(1,50,730,'A alpha'),(1,330,100,'continues')],
                        [('stem','Question'),('choice','A alpha continues')])
        self.assertTrue(any('one choice splits' in e for e in result['errors']))

    def test_same_page_profile_controls_whole_question(self):
        where=[(1,50,100,'Question'),(1,50,120,'A alpha'),(2,50,100,'B beta')]
        paras=[('stem','Question'),('choice','A alpha'),('choice','B beta')]
        self.assertTrue(any('cross pages' in e for e in self.pdf(where,paras)['errors']))
        self.assertEqual(self.pdf(where,paras,{'question_same_page':False})['errors'],[])

    def test_guide_gap_and_header_intrusion(self):
        r=self.pdf([(1,50,100,'Guide'),(1,50,160,'Passage')],
                   [('guide','Guide'),('passage','Passage')],{'header_bottom_y_pt':{'1':100}})
        self.assertTrue(any('gap after guide' in e for e in r['errors']))
        self.assertTrue(any('intrudes' in e for e in r['errors']))

    def test_missing_and_repeated_pdf_text_require_review(self):
        r=self.pdf([(1,50,100,'Repeated'),(1,50,120,'Repeated')],[('choice','Repeated'),('stem','Missing')])
        self.assertEqual(sum('missing/ambiguous' in v for v in r['review']),2)
        self.assertIn('No PDF paragraph locations verified',r['review'])

    def test_locate_does_not_join_unrelated_rows(self):
        self.assertEqual(locate('AC',[{'text':'A'},{'text':'B'},{'text':'C'}]),[])

    def test_choice_hanging_indent_from_actual_character_positions(self):
        # Raw PDF character geometry fixture, independent of installed fonts.
        class Page:
            rect=fitz.Rect(0,0,600,800)
            def get_drawings(self):return [{'items':[('l',fitz.Point(300,80),fitz.Point(300,750))],'width':1}]
            def get_text(self,mode):
                lines=[]
                for y,x,text in [(100,50,'① body'),(115,self.tail_x,'tail')]:
                    chars=[{'c':c,'origin':(x+i*5,y),'bbox':(x+i*5,y-10,x+i*5+5,y+2)} for i,c in enumerate(text)]
                    lines.append({'spans':[{'chars':chars}]})
                return {'blocks':[{'lines':lines}]}
        p=Page();p.tail_x=60
        m={'blocks':[{'paras':[{'role':'choice','paragraph_id':'c','text':'① body tail'}]}],
           'editorial_profile':{'guide_max_ink_gap_pt':10,'header_bottom_y_pt':{'1':80}}}
        self.assertEqual(inspect_pdf([p],m)['errors'],[])
        p.tail_x=50
        self.assertTrue(any('not aligned' in e for e in inspect_pdf([p],m)['errors']))


if __name__=='__main__':unittest.main()
