"""Isolated, bounded page inspection. No models, external resources or originals."""
import io
import json
import os
import re
import secrets
import signal
import subprocess
import tempfile
from pathlib import Path, PurePosixPath
from threading import Lock
from zipfile import BadZipFile, ZipFile

from defusedxml import ElementTree as SafeET
from fastapi import FastAPI, File, HTTPException, UploadFile

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
render_lock = Lock()
MAX_BYTES = 5 * 1024 * 1024


def probe_document() -> bytes:
    """Measure native single line height in this engine using trusted text."""
    output = io.BytesIO()
    paragraphs = []
    for family, label in [('Times New Roman', 'T'), ('Arial', 'A')]:
        for size in (9, 10, 11, 12, 13, 14, 16):
            paragraphs.append(f'<w:p><w:pPr><w:spacing w:line="240" w:lineRule="auto" w:after="0"/></w:pPr>'
                f'<w:r><w:rPr><w:rFonts w:ascii="{family}" w:hAnsi="{family}"/><w:sz w:val="{size * 2}"/></w:rPr>'
                f'<w:t>{label}{size}FIRST</w:t><w:br/><w:t>{label}{size}SECOND</w:t></w:r></w:p>')
    with ZipFile(output, 'w') as archive:
        archive.writestr('[Content_Types].xml', '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>')
        archive.writestr('_rels/.rels', '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>')
        archive.writestr('word/document.xml', '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>' + ''.join(paragraphs) + '<w:sectPr/></w:body></w:document>')
    return output.getvalue()


def freeze_fields(payload: bytes, page_marker: str | None) -> bytes:
    """Keep cached field text; replace a plain PAGE symbol with our own marker.

    No uploaded field instructions reach LibreOffice. The page marker is plain
    text, interpreted only by our PDF reader using the actual page index.
    """
    from lxml import etree

    root = etree.fromstring(payload, etree.XMLParser(resolve_entities=False, no_network=True))
    if root.getroottree().docinfo.doctype:
        raise ValueError('Active or linked fields')
    namespace = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'

    def page_symbol(instruction: str) -> bool:
        return bool(page_marker and re.fullmatch(r'\s*PAGE(?:\s+\\\*\s+MERGEFORMAT)?\s*', instruction, re.I))

    for field in list(root.iter(namespace + 'fldSimple')):
        if page_symbol(field.get(namespace + 'instr', '')):
            texts = list(field.iter(namespace + 't'))
            if not texts:
                texts = [etree.SubElement(etree.SubElement(field, namespace + 'r'), namespace + 't')]
            if texts:
                texts[0].text = page_marker
                for node in texts[1:]:
                    node.text = ''
        parent = field.getparent()
        index = parent.index(field)
        for child in list(field):
            parent.insert(index, child)
            index += 1
        parent.remove(field)
    stack = []
    for node in list(root.iter()):
        if node.tag == namespace + 'fldChar':
            kind = node.get(namespace + 'fldCharType')
            if kind == 'begin':
                stack.append({'instruction': '', 'result': False, 'page': False})
            elif kind == 'separate' and stack:
                stack[-1]['result'] = True
                stack[-1]['page'] = page_symbol(stack[-1]['instruction'])
                if stack[-1]['page']:
                    marker = etree.SubElement(node.getparent(), namespace + 't')
                    marker.text = page_marker
            elif kind == 'end' and stack:
                if not stack[-1]['result'] and page_symbol(stack[-1]['instruction']):
                    marker = etree.SubElement(node.getparent(), namespace + 't')
                    marker.text = page_marker
                stack.pop()
            node.getparent().remove(node)
        elif node.tag == namespace + 'instrText':
            if stack and not stack[-1]['result']:
                stack[-1]['instruction'] += node.text or ''
            node.getparent().remove(node)
        elif node.tag == namespace + 't' and any(s['page'] and s['result'] for s in stack):
            node.text = ''
    if stack:
        raise ValueError('Active or linked fields')
    return etree.tostring(root, encoding='utf-8', xml_declaration=True)


def safe_copy(data: bytes, page_marker: str | None = None) -> bytes:
    """A disposable copy: external links, fields, embedded code/objects are blocked."""
    output = io.BytesIO()
    try:
        with ZipFile(io.BytesIO(data)) as source, ZipFile(output, 'w') as target:
            entries = source.infolist()
            if len(entries) > 2000 or sum(e.file_size for e in entries) > 50 * 1024 * 1024:
                raise ValueError('Archive limit')
            for entry in entries:
                name = entry.filename
                if PurePosixPath(name).is_absolute() or '..' in PurePosixPath(name).parts:
                    raise ValueError('Unsafe package path')
                if any(part in name.casefold() for part in ('vbaproject', 'embeddings/', 'activex/')):
                    raise ValueError('Active objects')
                payload = source.read(entry)
                if name.endswith('.rels'):
                    tree = SafeET.fromstring(payload)
                    changed = False
                    for node in list(tree):
                        if node.get('TargetMode', '').casefold() == 'external':
                            tree.remove(node)
                            changed = True
                    if changed:
                        import xml.etree.ElementTree as ET
                        ET.register_namespace('', 'http://schemas.openxmlformats.org/package/2006/relationships')
                        payload = ET.tostring(tree, encoding='utf-8', xml_declaration=True)
                if name.endswith('.xml') and any(term in payload.upper() for term in (
                    b'DDEAUTO', b'INCLUDETEXT', b'INCLUDEPICTURE', b'ATTACHEDTEMPLATE', b'ALTCHUNK', b'<!DOCTYPE',
                )):
                    raise ValueError('Active or linked fields')
                if name.endswith('.xml') and any(term in payload for term in (b'fldSimple', b'fldChar', b'instrText')):
                    payload = freeze_fields(payload, page_marker)
                target.writestr(name, payload)
    except (BadZipFile, OSError) as exc:
        raise ValueError('Invalid archive') from exc
    return output.getvalue()


def inspect_pages(data: bytes) -> dict:
    import pymupdf

    with tempfile.TemporaryDirectory(prefix='render-') as temporary:
        work = Path(temporary)
        source = work / 'letter.docx'
        page_marker = 'SEDP' + secrets.token_hex(8)
        sanitized = safe_copy(data, page_marker)
        has_page_symbol = page_marker.encode() in sanitized
        source.write_bytes(sanitized)
        (work / 'probe.docx').write_bytes(probe_document())
        profile = work / 'profile'
        profile.mkdir()
        # Maximum macro-security and no link updates, even for renamed packages.
        (profile / 'user').mkdir()
        (profile / 'user/registrymodifications.xcu').write_text(
            '<?xml version="1.0"?><oor:items xmlns:oor="http://openoffice.org/2001/registry">'
            '<item oor:path="/org.openoffice.Office.Common/Security/Scripting">'
            '<prop oor:name="MacroSecurityLevel" oor:op="fuse"><value>3</value></prop></item>'
            '<item oor:path="/org.openoffice.Office.Writer/Content/Update">'
            '<prop oor:name="Link" oor:op="fuse"><value>2</value></prop></item></oor:items>',
            encoding='utf-8')
        diagnostic_file = (work / 'conversion.log').open('wb')
        process = subprocess.Popen([
            'soffice', f'-env:UserInstallation={profile.as_uri()}', '--headless', '--nologo',
            '--nodefault', '--norestore', '--convert-to', 'pdf:writer_pdf_Export',
            '--outdir', str(work), str(source), str(work / 'probe.docx'),
        ], env={**os.environ, 'HOME': str(work)}, stdout=diagnostic_file,
            stderr=diagnostic_file, start_new_session=True)
        try:
            returncode = process.wait(timeout=25)
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGKILL)
            process.wait(timeout=5)
            raise
        finally:
            diagnostic_file.close()
        pdf = work / 'letter.pdf'
        if returncode or not pdf.exists() or pdf.stat().st_size > 20 * 1024 * 1024:
            raise ValueError('Conversion failed')
        pages = []
        total_characters = total_lines = 0
        with pymupdf.open(pdf) as document:
            if len(document) > 30:
                raise ValueError('Page limit')
            for index, page in enumerate(document):
                lines = []
                page_counter_found = False
                for block in page.get_text('rawdict', flags=pymupdf.TEXTFLAGS_TEXT)['blocks']:
                    for line in block.get('lines', []):
                        spans = line['spans']
                        text = ''.join(char['c'] for span in spans for char in span['chars'])
                        page_counter_found |= page_marker in text
                        text = text.replace(page_marker, str(index + 1))
                        if not text.strip():
                            continue
                        total_characters += len(text)
                        total_lines += 1
                        if total_characters > 100000 or total_lines > 5000:
                            raise ValueError('Text layout limit')
                        visible = [char for span in spans for char in span['chars'] if char['c'].strip()]
                        bbox = [min(c['bbox'][0] for c in visible), min(c['bbox'][1] for c in visible),
                                max(c['bbox'][2] for c in visible), max(c['bbox'][3] for c in visible)]
                        lines.append({'text': text[:3000], 'bbox': bbox,
                            'baseline': spans[0]['origin'][1],
                            'fonts': sorted({span['font'] for span in spans}),
                            'sizes': sorted({round(span['size'], 2) for span in spans})})
                images = page.get_image_info()
                if len(images) > 300:
                    raise ValueError('Image layout limit')
                pages.append({'number': index + 1, 'width_pt': page.rect.width,
                              'height_pt': page.rect.height, 'lines': lines[:1500],
                              'page_counter_unresolved': has_page_symbol and not page_counter_found,
                              'image_boxes': [list(image['bbox']) for image in images]})
        single_heights = {}
        with pymupdf.open(work / 'probe.pdf') as probe:
            first = {}
            for page in probe:
                for block in page.get_text('dict', flags=pymupdf.TEXTFLAGS_TEXT)['blocks']:
                    for line in block.get('lines', []):
                        for span in line['spans']:
                            label = span['text'].strip()
                            if label.endswith('FIRST'):
                                first[label[:-5]] = span
                            elif label.endswith('SECOND') and label[:-6] in first:
                                key = label[:-6]
                                family = 'Times New Roman' if key.startswith('T') else 'Arial'
                                normalized = ''.join(c for c in span['font'].casefold() if c.isalnum())
                                if normalized.startswith('timesnewroman' if family == 'Times New Roman' else 'arial'):
                                    single_heights[f'{family}:{key[1:]}'] = round(span['origin'][1] - first[key]['origin'][1], 3)
        version = subprocess.run(['soffice', '--version'], capture_output=True, text=True,
                                 timeout=3, check=True).stdout.strip()[:60]
        return {'engine': f'{version}; PyMuPDF {pymupdf.VersionBind}', 'pages': pages, 'single_line_heights': single_heights,
                'original_word_layout_verified': False,
                'external_resources_loaded': False}


@app.get('/health')
def health() -> dict:
    return {'status': 'ready'}


@app.post('/inspect')
async def inspect(file: UploadFile = File(...)) -> dict:
    data = await file.read(MAX_BYTES + 1)
    if not data or len(data) > MAX_BYTES:
        raise HTTPException(413, 'Размер документа вне предела')
    if not render_lock.acquire(blocking=False):
        raise HTTPException(429, 'Рендерер занят')
    try:
        import asyncio
        return await asyncio.to_thread(inspect_pages, data)
    except Exception as exc:
        print(json.dumps({'event': 'renderer_failure', 'type': type(exc).__name__,
                          'stage': str(exc) if isinstance(exc, ValueError) and str(exc) in {
                              'Conversion failed', 'Page limit', 'Text layout limit', 'Archive limit',
                              'Active objects', 'Active or linked fields', 'Unsafe package path',
                          } else 'bounded_conversion'}), flush=True)
        raise HTTPException(422, 'Безопасная раскладка документа не получена') from None
    finally:
        render_lock.release()
