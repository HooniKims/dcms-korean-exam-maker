# 시험지 끝의 스마트기기 부정행위 경고문

등촌중학교는 2026년 12월 시험부터 원안지 맨 끝에 학교가 배포한 경고문 표를 넣는다. 이 학교 시험지를 만들 때는 묻지 않고 넣는다. 다른 학교의 시험지는 그 학교가 배포한 문구가 있을 때만 그 문구로 넣는다.

## 문구

```
※ 스마트기기 활용 부정행위 적발 시
• 성적: 적발 당일 모든 교시 과목 0점 처리. 이전 고사 일은 스마트기기 사용 기록 등 명확한 증거 확인 시 0점 처리
• 징계: 학교 징계 기준에 따라 징계 처분
```

학교가 정한 문구이므로 고쳐 쓰지 않는다. 줄 끝에 한두 글자가 남아도 이 표 안의 문구는 조절하지 않는다.

## 자리와 꼴

- 마지막 쪽에서 `<끝>`, 배점 집계(`합계 : 100점`) 다음에 온다. 그 뒤에는 아무것도 두지 않는다.
- 글자를 직접 치지 않는다. 학교가 배포한 hwpx의 표를 서식 그대로 가져와 ‘글자처럼 취급’ 표 한 문단으로 넣는다. 원본에서 뽑은 정의와 표가 `assets/smart-device-warning/`의 `definitions.xml`, `section0.xml`에 있다.
- ‘성적:’, ‘징계:’ 앞의 글머리표(•)는 원본 header의 `hh:bullets` 정의를 쓴다. 대상 문서에 이 정의가 없으면 함께 옮긴다.
- 배점 집계와 표 사이 간격은 문단 위 간격 700 HWPUNIT으로 두었다. 표가 다음 단이나 다음 쪽으로 넘어가면 앞쪽의 여백을 다시 나눈다. 경고문 때문에 쪽이 하나 늘어나면 보고한다.

## 넣는 법

`scripts/native_exam_components.py`의 `Components`를 자산 폴더를 바꿔 한 번 더 만들면 원본의 글자 모양, 문단 모양, 테두리 정의를 대상 문서로 옮길 수 있다.

```python
WARN = SKILL_DIR / "assets/smart-device-warning"

def warning_paragraph(header, bodyproto):
    wc = Components(header, asset_dir=WARN)
    ref = header.find("hh:refList", NS)
    if ref.find("hh:bullets", NS) is None:
        bullets = cp(wc.source.find(".//hh:bullets", NS))
        ref.insert(list(ref).index(ref.find("hh:paraProperties", NS)), bullets)
    tbl = cp(E.parse(str(WARN / "section0.xml")).getroot().find(".//hp:tbl", NS))
    for n in tbl.iter():
        for attr in ("borderFillIDRef", "charPrIDRef", "paraPrIDRef"):
            if attr in n.attrib:
                n.set(attr, wc.definition(attr[:-5], n.get(attr)))
    for x in tbl.findall(".//" + HP + "linesegarray"):
        x.getparent().remove(x)
    tbl.set("id", wc.uid())
    for p in tbl.iter(HP + "p"):
        p.set("id", wc.uid())
    wrapper_id = wc.definition("paraPr", "21")
    wrapper = header.find('.//hh:paraPr[@id="' + wrapper_id + '"]', NS)
    for x in wrapper.iter(HC + "prev"):
        x.set("value", "700")
    for x in wrapper.iter(HC + "left"):
        x.set("value", "0")
    p = cp(bodyproto)
    for child in list(p):
        p.remove(child)
    p.attrib.update(dict(paraPrIDRef=wrapper_id, styleIDRef="0", pageBreak="0", columnBreak="0"))
    r = E.SubElement(p, HP + "run", charPrIDRef=wc.definition("charPr", "7"))
    r.append(tbl)
    E.SubElement(r, HP + "t")
    return p
```

이 함수는 2026학년도 2학기 1학년 국어 기말고사 6쪽을 Windows 한글 2024에서 만들며 쓴 것이다. 스킬의 회귀 검사에는 아직 들어 있지 않으므로, 넣은 뒤 한글로 저장한 PDF에서 직접 확인한다.

## 확인할 것

- 제출용과 교사 확인용 PDF의 마지막 쪽 텍스트에 `스마트기기 활용 부정행위 적발 시`가 있는가.
- 표의 테두리, 글머리표, 글꼴이 학교 배포본과 같은가.
- 경고문이 `<끝>`과 배점 집계보다 뒤에 있고, 머리글·쪽 번호와 겹치지 않는가.
