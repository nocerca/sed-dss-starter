import asyncio
from io import BytesIO
from zipfile import ZipFile

import httpx
import pytest

from app.config import Settings
from app.layout import LayoutError, inspect_layout
from deploy.renderer import freeze_fields, safe_copy
from tests.test_api import document_file
from tests.tools.create_letter_demos import _bytes, baseline_document


def test_renderer_copy_keeps_unmodified_relationship_parts_and_blocks_external_targets():
    data = _bytes(baseline_document())
    with ZipFile(BytesIO(data)) as original, ZipFile(BytesIO(safe_copy(data))) as copied:
        for name in original.namelist():
            assert original.read(name) == copied.read(name)
    source = BytesIO()
    with ZipFile(source, 'w') as archive:
        archive.writestr('_rels/.rels', '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="bad" TargetMode="External" Target="file:///private/document" Type="example"/></Relationships>')
    with ZipFile(BytesIO(safe_copy(source.getvalue()))) as copied:
        assert b'file:///' not in copied.read('_rels/.rels')
        assert b'ns0:' not in copied.read('_rels/.rels')


@pytest.mark.parametrize('name,content', [('word/vbaProject.bin', b'macro'),
    ('word/embeddings/object.bin', b'object'), ('../outside', b'data'),
    ('word/document.xml', b'<field>DDEAUTO</field>')])
def test_active_or_escaping_renderer_packages_fail_closed(name, content):
    data = BytesIO()
    with ZipFile(data, 'w') as archive:
        archive.writestr(name, content)
    with pytest.raises(ValueError):
        safe_copy(data.getvalue())


@pytest.mark.parametrize('simple', [True, False])
def test_uploaded_fields_are_frozen_and_page_uses_only_a_plain_service_marker(simple):
    namespace = 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'
    if simple:
        fields = '<w:fldSimple w:instr="PAGE"><w:r><w:t>1</w:t></w:r></w:fldSimple>'
        fields += '<w:fldSimple w:instr="DATE"><w:r><w:t>cached date</w:t></w:r></w:fldSimple>'
    else:
        def complex_field(instruction, cached):
            return ('<w:r><w:fldChar w:fldCharType="begin"/></w:r><w:r><w:instrText>' + instruction +
                '</w:instrText></w:r><w:r><w:fldChar w:fldCharType="separate"/></w:r><w:r><w:t>' + cached +
                '</w:t></w:r><w:r><w:fldChar w:fldCharType="end"/></w:r>')
        fields = complex_field(' PAGE ', '1') + complex_field(' DATE ', 'cached date')
    xml = f'<w:p xmlns:w="{namespace}">{fields}</w:p>'.encode()
    output = freeze_fields(xml, 'SYNTHETIC_PAGE_MARKER')
    assert b'SYNTHETIC_PAGE_MARKER' in output and b'cached date' in output
    assert b'fldSimple' not in output and b'fldChar' not in output and b'instrText' not in output
    assert b'DATE' not in output and b'instr=' not in output


def test_layout_adapter_rejects_external_endpoint_before_network(monkeypatch):
    monkeypatch.setattr('app.layout.httpx.AsyncClient', lambda **kwargs: pytest.fail('No external network'))
    with pytest.raises(LayoutError):
        asyncio.run(inspect_layout(Settings(_env_file=None, layout_base_url='https://external.invalid'), b'data'))


@pytest.mark.parametrize('kind', ['timeout', 'bad_json', 'redirect', 'unsafe'])
def test_layout_failures_keep_local_rules_and_do_not_expose_body(client, headers, monkeypatch, kind):
    original = httpx.AsyncClient
    def reply(request):
        if kind == 'timeout':
            raise httpx.ReadTimeout('PRIVATE_RENDERER_CONTENT', request=request)
        if kind == 'redirect':
            return httpx.Response(302, headers={'Location': 'https://external.invalid'})
        if kind == 'unsafe':
            return httpx.Response(200, json={'engine': 'unsafe', 'pages': [], 'external_resources_loaded': True})
        return httpx.Response(200, text='PRIVATE_RENDERER_CONTENT')
    monkeypatch.setattr('app.layout.httpx.AsyncClient', lambda **kwargs: original(**kwargs, transport=httpx.MockTransport(reply)))
    monkeypatch.setattr('app.main.inspect_layout', inspect_layout)
    report = client.post('/api/v1/analyze', headers=headers, files={'file': document_file()}).json()
    assert report['status'] == 'partial' and report['metrics']['layout_check']['status'] == 'partial'
    assert any(f['code'] == 'CONTENT_VAGUE_DEADLINE' for f in report['findings'])
    assert 'PRIVATE_RENDERER_CONTENT' not in str(report['warnings'])
