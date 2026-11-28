# © 2026 Marlon Soares Sigales — Todos os direitos reservados.
"""
Conversor de PDF para o MarkItDown no navegador, com tabelas em CSV brasileiro.

O pdfplumber (que o MarkItDown usa para tabelas) depende de biblioteca nativa e não
roda no Pyodide. Aqui as tabelas são remontadas pela posição de cada letra na página
(dado do pdfminer): letras na mesma altura formam uma linha; espaços grandes separam
células; linhas seguidas com 2 ou mais células formam uma tabela. A tabela sai como
CSV com ";" (colunas) e quebra de linha (linhas), dentro de um bloco ```csv.
O resto do texto segue a ordem de leitura do próprio pdfminer.
"""
import io
from typing import Any, BinaryIO, List

from pdfminer.high_level import extract_pages, extract_text
from pdfminer.layout import LAParams, LTChar, LTTextBox, LTTextLine, LTAnno

from markitdown import DocumentConverter, DocumentConverterResult, StreamInfo

# Espaço entre letras (em fração do tamanho da fonte) que separa palavras e células.
GAP_PALAVRA = 0.15
GAP_CELULA = 0.8
# Uma linha só conta como linha de tabela se as células forem curtas (evita
# confundir texto em duas colunas, como em artigos, com tabela).
MAX_MEDIA_CELULA = 40
MIN_LINHAS_TABELA = 2


def _letras(obj, saida):
    if isinstance(obj, LTChar):
        if obj.get_text().strip():
            saida.append(obj)
        return
    if isinstance(obj, LTAnno):
        return
    try:
        for filho in obj:
            _letras(filho, saida)
    except TypeError:
        pass


def _linhas_por_altura(letras):
    """Agrupa letras pela altura (base) na página. Retorna lista de listas, de cima para baixo."""
    letras = sorted(letras, key=lambda c: (-round(c.y0, 1), c.x0))
    linhas = []
    for c in letras:
        tam = max(c.size, 1.0)
        for ln in linhas:
            if abs(ln["y"] - c.y0) <= tam * 0.35:
                ln["c"].append(c)
                break
        else:
            linhas.append({"y": c.y0, "c": [c]})
    linhas.sort(key=lambda ln: -ln["y"])
    return [sorted(ln["c"], key=lambda c: c.x0) for ln in linhas]


def _celulas(letras):
    """Divide uma linha em células: [(x0, x1, texto)]."""
    cel = []
    atual, x0, x1 = "", None, None
    ant = None
    for c in letras:
        tam = max(c.size, 1.0)
        if ant is not None:
            gap = c.x0 - ant.x1
            if gap > GAP_CELULA * tam:
                cel.append((x0, x1, atual.strip()))
                atual, x0 = "", None
            elif gap > GAP_PALAVRA * tam and not atual.endswith(" "):
                atual += " "
        if x0 is None:
            x0 = c.x0
        atual += c.get_text()
        x1 = c.x1
        ant = c
    if atual.strip():
        cel.append((x0, x1, atual.strip()))
    return cel


def _eh_linha_tabela(cel):
    if len(cel) < 2:
        return False
    media = sum(len(t) for _, _, t in cel) / len(cel)
    return media <= MAX_MEDIA_CELULA


def _colunas(blocos):
    """Une os intervalos horizontais das células de todas as linhas em colunas."""
    spans = sorted((x0, x1) for cel in blocos for x0, x1, _ in cel)
    cols = []
    for a, b in spans:
        if cols and a <= cols[-1][1]:
            cols[-1][1] = max(cols[-1][1], b)
        else:
            cols.append([a, b])
    return cols


def _campo_csv(t):
    t = t.replace("\r", " ").replace("\n", " ")
    if any(s in t for s in (';', '"')):
        t = '"' + t.replace('"', '""') + '"'
    return t


def _tabela_csv(linhas_cel):
    cols = _colunas(linhas_cel)
    saida = []
    for cel in linhas_cel:
        campos = [""] * len(cols)
        for x0, x1, t in cel:
            meio = (x0 + x1) / 2
            idx = 0
            for i, (a, b) in enumerate(cols):
                if a - 1 <= meio <= b + 1:
                    idx = i
                    break
            campos[idx] = (campos[idx] + " " + t).strip() if campos[idx] else t
        saida.append(";".join(_campo_csv(c) for c in campos))
    return "\n".join(saida)


def _tabelas_da_pagina(pagina):
    """Retorna [(caixa (x0,y0,x1,y1), csv)] das tabelas da página."""
    letras = []
    _letras(pagina, letras)
    if not letras:
        return []
    linhas = _linhas_por_altura(letras)
    tabelas, bloco = [], []

    def fechar():
        if len(bloco) >= MIN_LINHAS_TABELA:
            todas = [c for ln, _ in bloco for c in ln]
            caixa = (min(c.x0 for c in todas) - 1, min(c.y0 for c in todas) - 1,
                     max(c.x1 for c in todas) + 1, max(c.y1 for c in todas) + 1)
            tabelas.append((caixa, _tabela_csv([cel for _, cel in bloco])))
        bloco.clear()

    for ln in linhas:
        cel = _celulas(ln)
        if _eh_linha_tabela(cel):
            bloco.append((ln, cel))
        else:
            fechar()
    fechar()
    return tabelas


def _dentro(obj, caixa):
    cx = (obj.x0 + obj.x1) / 2
    cy = (obj.y0 + obj.y1) / 2
    return caixa[0] <= cx <= caixa[2] and caixa[1] <= cy <= caixa[3]


def pdf_para_markdown(dados: bytes) -> str:
    partes: List[str] = []
    achou_tabela = False
    for pagina in extract_pages(io.BytesIO(dados), laparams=LAParams()):
        tabelas = _tabelas_da_pagina(pagina)
        if tabelas:
            achou_tabela = True
        emitidas = set()
        textos = []
        for caixa_txt in pagina:
            if not isinstance(caixa_txt, (LTTextBox, LTTextLine)):
                continue
            # Linha a linha, para que só as linhas dentro da tabela sejam trocadas.
            linhas = list(caixa_txt) if isinstance(caixa_txt, LTTextBox) else [caixa_txt]
            buf = []
            for ln in linhas:
                alvo = None
                for i, (caixa, _) in enumerate(tabelas):
                    if _dentro(ln, caixa):
                        alvo = i
                        break
                if alvo is None:
                    buf.append(ln.get_text().rstrip("\n"))
                    continue
                if buf:
                    textos.append("\n".join(buf).strip())
                    buf = []
                if alvo not in emitidas:
                    emitidas.add(alvo)
                    textos.append("```csv\n" + tabelas[alvo][1] + "\n```")
            if buf:
                textos.append("\n".join(buf).strip())
        # Tabela que não caiu em nenhuma caixa de texto (raro): vai ao fim da página.
        for i, (_, csv) in enumerate(tabelas):
            if i not in emitidas:
                textos.append("```csv\n" + csv + "\n```")
        partes.append("\n\n".join(t for t in textos if t))
    md = "\n\n".join(p for p in partes if p).strip()
    if not achou_tabela or not md:
        # Sem tabela: mantém exatamente o texto do pdfminer (melhor para texto corrido).
        md = extract_text(io.BytesIO(dados)).strip() or md
    return md


class PdfTabelasCsvConverter(DocumentConverter):
    def accepts(self, file_stream: BinaryIO, stream_info: StreamInfo, **kwargs: Any) -> bool:
        ext = (stream_info.extension or "").lower()
        mime = (stream_info.mimetype or "").lower()
        return ext == ".pdf" or mime.startswith("application/pdf") or mime.startswith("application/x-pdf")

    def convert(self, file_stream: BinaryIO, stream_info: StreamInfo, **kwargs: Any) -> DocumentConverterResult:
        return DocumentConverterResult(markdown=pdf_para_markdown(file_stream.read()))
