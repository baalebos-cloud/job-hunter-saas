"""ATS readability check for an uploaded resume file (PDF or DOCX).

Answers one question: can an applicant tracking system read this file
correctly? It looks at the file itself, not at any job: whether the text can be
extracted, the layout (columns, tables, text boxes, headers), contact details,
standard section headings, dates, length, images and unreadable symbols.

Deterministic and offline: no AI, no network, and the same file always gets the
same result. It never blocks an upload or an application; it only explains
what to fix. Nothing from the resume is logged or stored beyond the result
(labels, counts and short fixed explanations, never resume text).
"""
from __future__ import annotations

import io
import logging
import re

logger = logging.getLogger(__name__)

VERSION = 2
GOOD, FAIR = 80, 60

# Standard headings in the languages Baalebos reads. Matched against short lines only.
SECTION_WORDS = {
    'experience': ['experience', 'work experience', 'professional experience', 'employment', 'employment history',
                   'work history', 'career history', 'relevant experience', 'expérience', 'expérience professionnelle',
                   'experiencia', 'experiencia laboral', 'experiencia profesional', 'berufserfahrung', 'erfahrung',
                   'esperienza', 'esperienza professionale', 'experiência', 'experiência profissional', 'werkervaring'],
    'education': ['education', 'academic background', 'qualifications', 'academic qualifications', 'formation',
                  'éducation', 'educación', 'formación', 'ausbildung', 'bildung', 'istruzione', 'formazione',
                  'educação', 'formação', 'opleiding'],
    'skills': ['skills', 'technical skills', 'core skills', 'key skills', 'core competencies', 'competencies',
               'expertise', 'areas of expertise', 'compétences', 'habilidades', 'competencias', 'kenntnisse',
               'fähigkeiten', 'kompetenzen', 'competenze', 'competências', 'vaardigheden'],
    'summary': ['summary', 'professional summary', 'career summary', 'profile', 'professional profile', 'about me',
                'objective', 'career objective', 'profil', 'perfil', 'resumen', 'profilo', 'sobre mim', 'over mij'],
}
SECTION_LABELS = {'experience': 'Experience', 'education': 'Education', 'skills': 'Skills', 'summary': 'Summary'}

# Weights add up to 100. A warning earns half the weight, a failure none.
WEIGHTS = {'text': 25, 'layout': 15, 'contact': 15, 'sections': 15, 'dates': 8, 'length': 8, 'symbols': 6,
           'images': 4, 'header': 4}

_EMAIL = re.compile(r'[\w.+-]+@[\w-]+(?:\.[\w-]+)+')
_PHONE = re.compile(r'(?<![\w/])(?:\+\d{1,3}[\s.-]?)?(?:\(\d{1,4}\)[\s.-]?)?\d{2,5}(?:[\s.-]?\d{2,5}){1,4}(?![\w/])')
_YEAR_RANGE = re.compile(r'^(19|20)\d{2}\s*[-–]\s*(19|20)\d{2}$')
_YEAR = re.compile(r'(?<!\d)(19[5-9]\d|20[0-4]\d)(?!\d)')
_MONTH_YEAR = re.compile(r'(?i)\b(jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?\s+(19|20)\d{2}\b'
                         r'|\b(0?[1-9]|1[0-2])\s*[/.-]\s*(19|20)\d{2}\b')
_WORD = re.compile(r'[^\W_][\w\'’.+#/-]*')
# Private-use code points (icon fonts), replacement characters and unmapped glyph codes.
_BAD_GLYPH = re.compile(r'[-�]|\(cid:\d+\)')


def _check(cid: str, label: str, status: str, detail: str) -> dict:
    return {'id': cid, 'label': label, 'status': status, 'detail': detail}


def _norm_heading(line: str) -> str:
    return re.sub(r'[\s:•·|\-–—_]+$', '', re.sub(r'^[\s•·|\-–—_#\d.]+', '', line)).strip().casefold()


def found_sections(text: str) -> set[str]:
    found = set()
    for raw in text.splitlines():
        line = _norm_heading(raw)
        if not line or len(line) > 40:
            continue
        for key, words in SECTION_WORDS.items():
            if line in words:
                found.add(key)
    return found


_LINKS = (('LinkedIn', re.compile(r'(?i)linkedin\.com/(in|pub)/[\w\-%.]+')),
          ('GitHub', re.compile(r'(?i)github\.com/[\w\-]+')),
          ('GitLab', re.compile(r'(?i)gitlab\.com/[\w\-]+')),
          ('website', re.compile(r'(?i)\b(https?://|www\.)[\w\-]+(\.[\w\-]+)+')))


def _join(items: list[str]) -> str:
    return items[0] if len(items) == 1 else f'{", ".join(items[:-1])} and {items[-1]}'


def _contact_found(head: str) -> list[str]:
    """Contact routes at the top of the resume. A phone number is optional: many good
    resumes list only an email and profile links (LinkedIn, GitHub, portfolio)."""
    found = ['Email'] if _EMAIL.search(head) else []
    if _phone(head):
        found.append('phone')
    named = set()
    for name, pattern in _LINKS:
        if pattern.search(head) and not (name == 'website' and named):
            found.append(name)
            named.add(name)
    return found


def _phone(text: str) -> bool:
    for match in _PHONE.finditer(text):
        value = match.group(0).strip()
        digits = re.sub(r'\D', '', value)
        if 9 <= len(digits) <= 15 and not _YEAR_RANGE.match(value):
            return True
    return False


# ── File inspection ──────────────────────────────────────────────────────────

def _inspect_pdf(content: bytes) -> dict:
    import pdfplumber
    from backend.app.utils.text_extraction import X_TOLERANCE, find_gutter, pdf_page_text
    info = {'pages': 0, 'text': '', 'columns': 0, 'images': 0, 'large_images': 0, 'tables': 0,
            'header_only_contact': False, 'text_boxes': 0}
    parts = []
    with pdfplumber.open(io.BytesIO(content)) as pdf:
        info['pages'] = len(pdf.pages)
        for page in pdf.pages[:6]:
            words = page.extract_words(x_tolerance=X_TOLERANCE)
            if words and find_gutter(words, float(page.width)) is not None:
                info['columns'] += 1
            area = float(page.width) * float(page.height) or 1.0
            for image in page.images:
                info['images'] += 1
                w = abs(float(image.get('x1', 0)) - float(image.get('x0', 0)))
                h = abs(float(image.get('bottom', 0)) - float(image.get('top', 0)))
                if w * h > 0.25 * area:
                    info['large_images'] += 1
            try:
                info['tables'] += len(page.find_tables())
            except Exception:  # table detection is best effort
                pass
            parts.append(pdf_page_text(page))
    info['text'] = '\n'.join(parts).strip()
    return info


def _inspect_docx(content: bytes) -> dict:
    from docx import Document
    from docx.oxml.ns import qn
    from backend.app.utils.text_extraction import docx_text
    doc = Document(io.BytesIO(content))
    body = doc.element.body
    text = docx_text(doc)
    body_text = '\n'.join(''.join(t.text or '' for t in p.iter(qn('w:t'))) for p in body)
    info = {'pages': None, 'text': text, 'columns': 0, 'images': 0, 'large_images': 0,
            'tables': len(body.findall(qn('w:tbl'))),
            'text_boxes': len(list(body.iter(qn('w:txbxContent')))),
            'header_only_contact': False}
    for section in doc.sections:
        cols = section._sectPr.find(qn('w:cols'))
        if cols is not None and int(cols.get(qn('w:num'), '1') or 1) > 1:
            info['columns'] += 1
    info['images'] = len(list(body.iter(qn('w:drawing')))) + len(list(body.iter(qn('w:pict'))))
    # Contact details that exist only in the header or footer.
    info['header_only_contact'] = bool(_EMAIL.search(text)) and not _EMAIL.search(body_text)
    return info


# ── The check ────────────────────────────────────────────────────────────────

def check(content: bytes, filename: str) -> dict:
    """Readability report for one resume file. Never raises."""
    kind = 'docx' if (filename or '').lower().endswith('.docx') else 'pdf'
    try:
        info = _inspect_docx(content) if kind == 'docx' else _inspect_pdf(content)
    except Exception as exc:
        logger.warning('ats_check_unreadable kind=%s error_type=%s', kind, type(exc).__name__)
        return _report(kind, None, [_check('text', 'Text can be read', 'fail',
                                           'The file could not be opened as a document. Save it again as PDF or DOCX.')])
    return _report(kind, info, _checks(kind, info))


def _checks(kind: str, info: dict) -> list[dict]:
    from backend.app.utils.ocr import needs_ocr
    text = info['text']
    out = []
    if needs_ocr(text):
        out.append(_check('text', 'Text can be read', 'fail',
                          'The text is an image (a scan or a picture of a resume) or uses an unreadable font. Most '
                          'applicant tracking systems read nothing from it. Export it again as a text PDF or DOCX.'))
        return out
    out.append(_check('text', 'Text can be read', 'pass', 'The words can be selected and copied, so an ATS can read them.'))

    problems = []
    if info['columns']:
        problems.append('two columns' + (f' on {info["columns"]} page(s)' if kind == 'pdf' else ''))
    if info['tables']:
        problems.append(f'{info["tables"]} table(s)')
    if info['text_boxes']:
        problems.append(f'{info["text_boxes"]} text box(es)')
    if problems:
        out.append(_check('layout', 'Simple one-column layout', 'warn',
                          f'Found {", ".join(problems)}. Many ATS read straight across the page and mix up lines '
                          'from columns, tables and text boxes. A single column is safest.'))
    else:
        out.append(_check('layout', 'Simple one-column layout', 'pass', 'One column, no tables or text boxes.'))

    head = '\n'.join(text.splitlines()[:40])
    found = _contact_found(head)
    if 'Email' in found:
        out.append(_check('contact', 'Contact details', 'pass', f'{_join(found)} found as readable text at the top.'))
    elif found:
        out.append(_check('contact', 'Contact details', 'warn',
                          f'{_join(found)} found, but no email address. Add your email as plain text at the top: '
                          'it is the contact ATS and recruiters rely on.'))
    else:
        out.append(_check('contact', 'Contact details', 'fail',
                          'No email address or profile link found near the top. Add your email (and LinkedIn or GitHub '
                          'if you have them) as plain text, not in an image or icon.'))

    if kind == 'docx':
        if info['header_only_contact']:
            out.append(_check('header', 'Contact details in the main text', 'warn',
                              'Your email is only in the page header or footer, which some ATS skip. '
                              'Put your contact details in the body of the page.'))
        else:
            out.append(_check('header', 'Contact details in the main text', 'pass',
                              'Contact details are in the body of the page.'))

    sections = found_sections(text)
    missing = [SECTION_LABELS[k] for k in ('experience', 'education', 'skills') if k not in sections]
    if not missing:
        out.append(_check('sections', 'Standard section headings', 'pass',
                          'Experience, Education and Skills headings were found.'))
    else:
        status = 'fail' if len(missing) == 3 else 'warn'
        out.append(_check('sections', 'Standard section headings', status,
                          f'No heading found for: {", ".join(missing)}. ATS look for standard headings such as '
                          '"Experience", "Education" and "Skills"; creative headings can be missed.'))

    years = _YEAR.findall(text)
    if len(years) >= 2:
        detail = 'Dates were found for your roles and studies.'
        if not _MONTH_YEAR.search(text):
            detail += ' Adding the month (for example "Mar 2021") helps ATS calculate experience.'
        out.append(_check('dates', 'Dates for each role', 'pass', detail))
    else:
        out.append(_check('dates', 'Dates for each role', 'warn',
                          'Few or no dates found. Add start and end dates (for example "Mar 2021 – Jun 2023") to each role.'))

    words = len(_WORD.findall(text))
    pages = info.get('pages')
    if words < 200:
        out.append(_check('length', 'Length', 'warn', f'{words} words: very short. Describe your main roles and results.'))
    elif words > 1300 or (pages and pages > 3):
        size = f'{words:,} words' + (f' on {pages} pages' if pages else '')
        out.append(_check('length', 'Length', 'warn', f'{size}: long. Recruiters and ATS favour 1–2 pages; '
                                                      'shorten older or less relevant roles.'))
    else:
        out.append(_check('length', 'Length', 'pass', f'{words:,} words' + (f' on {pages} page(s).' if pages else '.')))

    bad = len(_BAD_GLYPH.findall(text))
    if bad >= 3:
        out.append(_check('symbols', 'Plain characters', 'warn',
                          f'{bad} symbols (icons or special bullets) may show as empty boxes in an ATS. '
                          'Use plain bullets and write labels such as "Email:" instead of icons.'))
    else:
        out.append(_check('symbols', 'Plain characters', 'pass', 'No icon fonts or unreadable symbols.'))

    if info['large_images']:
        out.append(_check('images', 'Images and graphics', 'warn',
                          'A large image or graphic covers part of the page. Any text inside it is invisible to an ATS.'))
    elif info['images']:
        out.append(_check('images', 'Images and graphics', 'pass',
                          f'{info["images"]} small image(s), such as a photo or logo. ATS ignore them; make sure no '
                          'information appears only in an image.'))
    else:
        out.append(_check('images', 'Images and graphics', 'pass', 'No images.'))
    return out


def _report(kind: str, info: dict | None, checks: list[dict]) -> dict:
    earned = total = 0.0
    for c in checks:
        weight = WEIGHTS.get(c['id'], 0)
        total += weight
        earned += weight * {'pass': 1.0, 'warn': 0.5}.get(c['status'], 0.0)
    if any(c['id'] == 'text' and c['status'] == 'fail' for c in checks):
        score = 10 if info is not None else 0
    else:
        score = round(100 * earned / total) if total else 0
    grade = 'good' if score >= GOOD else 'fair' if score >= FAIR else 'poor'
    return {
        'version': VERSION, 'score': score, 'grade': grade,
        'label': {'good': 'Easy for ATS to read', 'fair': 'A few fixes recommended',
                  'poor': 'Hard for ATS to read'}[grade],
        'file_type': kind.upper(), 'pages': info.get('pages') if info else None,
        'checks': checks,
        'issues': sum(c['status'] != 'pass' for c in checks),
    }


def summary(report: dict | None) -> dict | None:
    """The short form kept on an application for employers: score, grade and issue labels."""
    if not isinstance(report, dict) or 'score' not in report:
        return None
    return {'score': report['score'], 'grade': report['grade'], 'label': report.get('label'),
            'issues': [c['label'] for c in report.get('checks', []) if c.get('status') != 'pass']}
