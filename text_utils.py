"""Motor do Conversor de Textos.

Quase tudo passa pelo pandoc (que vem embutido no pacote pypandoc_binary). As exceções:

- PDF de entrada: o pandoc não lê PDF. O texto é extraído com a PyMuPDF, que reconstrói títulos,
  negrito/itálico, listas, tabelas e imagens num HTML intermediário, e esse HTML segue pelo pandoc.
- PDF de saída: o pandoc precisaria de LaTeX instalado. Em vez disso, o pandoc gera HTML e a
  PyMuPDF (Story) diagrama as páginas.
- TXT de entrada: vira HTML com um parágrafo por bloco e as quebras de linha preservadas
  (pelo leitor de Markdown, asteriscos e linhas soltas seriam reinterpretados).
- DOC (Word antigo): no Mac é aberto pelo textutil do sistema; no Windows, pelo Word, se instalado.

Arquivos de texto em codificações antigas (Windows-1252, Latin-1) são relidos como UTF-8 antes.
"""

import html
import os
import re
import shutil
import subprocess
import sys
import tempfile
from collections import Counter

import pymupdf
import pypandoc

# --------------------------------------------------------------------------- formatos
# chave: (rótulo, escritor do pandoc, extensão do arquivo gerado)
OUTPUT_FORMATS = {
    "txt": ("TXT", "plain", ".txt"),
    "md": ("MD", "gfm", ".md"),
    "html": ("HTML", "html5", ".html"),
    "docx": ("DOCX", "docx", ".docx"),
    "odt": ("ODT", "odt", ".odt"),
    "rtf": ("RTF", "rtf", ".rtf"),
    "pdf": ("PDF", None, ".pdf"),
    "epub": ("EPUB", "epub3", ".epub"),
    # menos comuns: ficam no menu "Outros"
    "pptx": ("PowerPoint (.pptx)", "pptx", ".pptx"),
    "latex": ("LaTeX (.tex)", "latex", ".tex"),
    "rst": ("reStructuredText (.rst)", "rst", ".rst"),
    "asciidoc": ("AsciiDoc (.adoc)", "asciidoc", ".adoc"),
    "org": ("Org-mode (.org)", "org", ".org"),
    "typst": ("Typst (.typ)", "typst", ".typ"),
    "mediawiki": ("MediaWiki (.wiki)", "mediawiki", ".wiki"),
    "dokuwiki": ("DokuWiki (.txt)", "dokuwiki", ".txt"),
    "textile": ("Textile (.textile)", "textile", ".textile"),
    "jira": ("Jira (.txt)", "jira", ".txt"),
    "bbcode": ("BBCode (.txt)", "bbcode", ".txt"),
    "fb2": ("FictionBook (.fb2)", "fb2", ".fb2"),
    "docbook": ("DocBook (.xml)", "docbook5", ".xml"),
    "ipynb": ("Jupyter (.ipynb)", "ipynb", ".ipynb"),
    "markdown_pandoc": ("Markdown do pandoc (.md)", "markdown", ".md"),
}
MAIN_FORMATS = ["txt", "md", "html", "docx", "odt", "rtf", "pdf", "epub"]
OTHER_FORMATS = [k for k in OUTPUT_FORMATS if k not in MAIN_FORMATS]

# Saídas binárias (o pandoc grava direto no arquivo) e saídas independentes (com cabeçalho completo).
_BINARY = {"docx", "odt", "epub", "pptx"}
_STANDALONE = {"html", "rtf", "latex", "docbook", "fb2", "typst"}
# Saídas de texto que só apontam para imagens: as imagens vão para uma pasta ao lado.
_MEDIA_FOLDER = {"md", "markdown_pandoc", "rst", "asciidoc", "org", "typst", "mediawiki",
                 "dokuwiki", "textile", "latex", "docbook"}

# extensão de entrada -> leitor do pandoc ("pdf", "txt" e "doc" têm tratamento próprio)
INPUT_READERS = {
    ".txt": "txt", ".text": "txt", ".log": "txt",
    ".md": "markdown", ".markdown": "markdown", ".mdown": "markdown", ".mkd": "markdown",
    ".html": "html", ".htm": "html", ".xhtml": "html",
    ".docx": "docx", ".odt": "odt", ".rtf": "rtf", ".epub": "epub",
    ".pdf": "pdf", ".doc": "doc",
    ".pptx": "pptx", ".xlsx": "xlsx",
    ".tex": "latex", ".latex": "latex",
    ".rst": "rst", ".org": "org", ".adoc": "asciidoc", ".asciidoc": "asciidoc",
    ".typ": "typst", ".wiki": "mediawiki", ".mediawiki": "mediawiki",
    ".textile": "textile", ".fb2": "fb2", ".ipynb": "ipynb",
    ".xml": "docbook", ".dbk": "docbook", ".opml": "opml",
    ".csv": "csv", ".tsv": "tsv", ".djot": "djot",
}
INPUT_EXTENSIONS = set(INPUT_READERS)

# Leitores que recebem arquivos de texto puro (precisam estar em UTF-8 para o pandoc).
_TEXT_READERS = {"txt", "markdown", "html", "latex", "rst", "org", "asciidoc", "typst",
                 "mediawiki", "textile", "fb2", "docbook", "opml", "csv", "tsv", "djot", "ipynb"}

PDF_PAGE_SIZES = {"A4": "a4", "Carta": "letter"}
PDF_FONTS = {"Serifada": "serif", "Sem serifa": "sans-serif"}

_NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0  # sem janela preta do console no Windows


def is_supported(path):
    return os.path.splitext(path)[1].lower() in INPUT_EXTENSIONS


def parallel_workers():
    return max(1, min(4, (os.cpu_count() or 2) - 1))


def output_extension(fmt):
    return OUTPUT_FORMATS[fmt][2]


# --------------------------------------------------------------------------- pandoc
def _pandoc_path():
    """Prefere o pandoc embutido no pypandoc_binary (versão conhecida); se não houver, usa o do sistema."""
    embutido = os.path.join(os.path.dirname(pypandoc.__file__), "files",
                            "pandoc.exe" if sys.platform == "win32" else "pandoc")
    if os.path.isfile(embutido):
        return embutido
    try:
        caminho = pypandoc.get_pandoc_path()
    except OSError:
        caminho = None
    # o pypandoc devolve só "pandoc" quando ele está no PATH
    caminho = caminho and (caminho if os.path.isfile(caminho) else shutil.which(caminho))
    if not caminho:
        raise RuntimeError("Pandoc não encontrado. Instale com  pip install pypandoc_binary")
    return caminho


def _pandoc(args, cwd=None):
    proc = subprocess.run(
        [_pandoc_path(), *args], cwd=cwd, capture_output=True, creationflags=_NO_WINDOW,
    )
    if proc.returncode != 0:
        msg = proc.stderr.decode("utf-8", "replace").strip() or f"pandoc saiu com código {proc.returncode}"
        raise RuntimeError(msg)
    return proc.stdout


# --------------------------------------------------------------------------- leitura
def _decode(data):
    """Bytes de um arquivo de texto -> str, aceitando UTF-8 (com ou sem BOM), UTF-16 e Windows-1252."""
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace")


def _txt_to_html(texto):
    """Texto puro -> HTML: blocos separados por linha em branco viram parágrafos; as quebras de
    linha dentro de um bloco são mantidas."""
    texto = texto.replace("\r\n", "\n").replace("\r", "\n")
    blocos = [b for b in re.split(r"\n\s*\n", texto) if b.strip()]
    partes = []
    for bloco in blocos:
        linhas = [html.escape(l.rstrip()) for l in bloco.strip("\n").split("\n")]
        partes.append("<p>" + "<br>\n".join(linhas) + "</p>")
    return "<html><body>\n" + "\n".join(partes) + "\n</body></html>"


def _doc_to_docx(path, work):
    """Word 97-2003 (.doc) -> (arquivo, leitor do pandoc)."""
    if sys.platform == "darwin" and shutil.which("textutil"):
        destino = os.path.join(work, "doc.html")
        subprocess.run(
            ["textutil", "-convert", "html", path, "-output", destino],
            check=True, capture_output=True,
        )
        with open(destino, encoding="utf-8", errors="replace") as f:
            conteudo = f.read()
        # o textutil marca tabulações com <span class="Apple-tab-span">; viram espaço simples
        conteudo = re.sub(r'<span class="Apple-tab-span"[^>]*>.*?</span>', " ", conteudo, flags=re.S)
        conteudo = re.sub(r"<p([^>]*)>\s*[•◦▪]\s*", r"<p\1>• ", conteudo)
        with open(destino, "w", encoding="utf-8") as f:
            f.write(conteudo)
        return destino, "html"
    if sys.platform == "win32":
        try:
            import win32com.client  # pywin32, opcional
        except ImportError:
            win32com = None
        if win32com:
            destino = os.path.join(work, "doc.docx")
            word = win32com.client.DispatchEx("Word.Application")
            try:
                word.Visible = False
                doc = word.Documents.Open(os.path.abspath(path), ReadOnly=True)
                doc.SaveAs2(destino, FileFormat=16)  # wdFormatDocumentDefault (.docx)
                doc.Close(False)
            finally:
                word.Quit()
            return destino, "docx"
    raise RuntimeError(
        "Arquivos .doc (Word 97-2003) só podem ser lidos no Mac. "
        "Abra o arquivo no Word ou no LibreOffice e salve como .docx."
    )


# --------------------------------------------------------------------------- PDF -> HTML
# O travessão (– ou —) fica fora: em português ele abre falas de diálogo.
_BULLETS = ("•", "◦", "▪", "‣", "●", "○", "■", "-", "*", "·")
_NUMBERED = re.compile(r"^\s*(\d{1,3}|[a-zA-Z])[.)]\s+")


def _span_html(span):
    texto = html.escape(span["text"])
    if not texto.strip():
        return texto
    flags = span["flags"]
    nome = span.get("font", "").lower()
    negrito = bool(flags & 16) or "bold" in nome or "black" in nome or "heavy" in nome
    italico = bool(flags & 2) or "italic" in nome or "oblique" in nome
    if negrito:
        texto = f"<strong>{texto}</strong>"
    if italico:
        texto = f"<em>{texto}</em>"
    return texto


def _manter_hifen(antes, depois, vocabulario):
    """A linha terminou em "antes-" e a seguinte começa com "depois": o hífen faz parte da palavra?
    Primeiro vale como o próprio documento escreve a palavra no meio das linhas; sem essa pista,
    regras conservadoras do português."""
    antes, depois = antes.lower(), depois.lower()
    if f"{antes}-{depois}" in vocabulario:
        return True
    if antes + depois in vocabulario:
        return False
    return (
        "-" in antes  # pé-de- / moleque
        or antes in ("bem", "recém", "vice")
        or depois in ("feira", "lhe", "lhes")  # segunda-feira, disse-lhe
    )


def _join_lines(linhas, vocabulario=frozenset()):
    """Junta as linhas de um parágrafo, desfazendo hifenização de fim de linha."""
    resultado = ""
    for linha in linhas:
        if not resultado:
            resultado = linha
        elif re.search(r"\w-$", resultado) and linha[:1].islower():
            antes = re.search(r"([\w-]+)-$", resultado).group(1)
            depois = re.match(r"\w*", linha).group(0)
            if not _manter_hifen(antes, depois, vocabulario):
                resultado = resultado[:-1]
            resultado += linha
        else:
            resultado += " " + linha
    # tags iguais coladas (ex.: </strong> <strong>) ficam como uma só
    return re.sub(r"</(strong|em)>(\s*)<\1>", r"\2", resultado)


def _inside(bbox, area):
    x0, y0, x1, y1 = bbox
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    return area[0] <= cx <= area[2] and area[1] <= cy <= area[3]


def _table_html(tabela):
    linhas = tabela.extract()
    if not linhas:
        return ""
    def cel(c):
        return html.escape((c or "").replace("\n", " ").strip())
    partes = ["<table>", "<thead><tr>" + "".join(f"<th>{cel(c)}</th>" for c in linhas[0]) + "</tr></thead>",
              "<tbody>"]
    for linha in linhas[1:]:
        partes.append("<tr>" + "".join(f"<td>{cel(c)}</td>" for c in linha) + "</tr>")
    partes.append("</tbody></table>")
    return "\n".join(partes)


def _texto_da_linha(linha):
    return "".join(s["text"] for s in linha["spans"]).strip()


def _blocos_repetidos(paginas):
    """Cabeçalhos e rodapés: texto no topo ou no pé que se repete em pelo menos metade das páginas
    (no mínimo duas), ignorando os números. Devolve os blocos a descartar; a primeira ocorrência
    fica, para não perder um título ou aviso que só exista ali."""
    ocorrencias = {}
    for n, (page, dados, _) in enumerate(paginas):
        altura = page.rect.height
        for bloco in dados["blocks"]:
            _, y0, _, y1 = bloco["bbox"]
            zona = "topo" if y1 < altura * 0.12 else "pe" if y0 > altura * 0.88 else None
            texto = " ".join(_texto_da_linha(l) for l in bloco.get("lines", [])).strip()
            if zona and texto:
                chave = (zona, re.sub(r"\d+", "#", " ".join(texto.split()).casefold()))
                ocorrencias.setdefault(chave, []).append((n, id(bloco)))
    minimo = max(2, (len(paginas) + 1) // 2)
    return {
        bloco for lista in ocorrencias.values() if len({n for n, _ in lista}) >= minimo
        for _, bloco in lista[1:]
    }


_LETRA = re.compile(r"^\s*([a-zA-Z])([.)])\s+")


def _itens_com_letra(blocos):
    """Uma letra seguida de "." ou ")" só abre item de lista se houver a vizinha em sequência (a, b...)
    no mesmo bloco ou no bloco ao lado; sozinha, costuma ser inicial de nome ("A. Silva").
    Devolve os pares (id do bloco, texto da linha) que são itens."""
    marcas = []
    for i, bloco in enumerate(blocos):
        for linha in bloco.get("lines", []):
            texto = _texto_da_linha(linha)
            m = _LETRA.match(texto)
            if m:
                marcas.append((i, (id(bloco), texto), m.group(1), m.group(2)))
    itens = set()
    for (i, a, letra_a, sinal_a), (j, b, letra_b, sinal_b) in zip(marcas, marcas[1:]):
        if j - i <= 1 and sinal_a == sinal_b and ord(letra_b) == ord(letra_a) + 1:
            itens.update((a, b))
    return itens


def pdf_to_html(path, media_dir):
    """Reconstrói a estrutura de um PDF (títulos, parágrafos, listas, tabelas e imagens) em HTML.
    As imagens são gravadas em media_dir e referenciadas por caminho relativo a ele."""
    doc = pymupdf.open(path)
    if doc.needs_pass:
        raise RuntimeError("Este PDF é protegido por senha.")

    paginas = []
    tamanhos = Counter()
    for page in doc:
        # sem PRESERVE_LIGATURES: "ﬁ" sai como "fi"
        flags = pymupdf.TEXTFLAGS_DICT & ~pymupdf.TEXT_PRESERVE_LIGATURES
        dados = page.get_text("dict", sort=True, flags=flags)
        try:
            tabelas = list(page.find_tables().tables)
        except Exception:
            tabelas = []
        paginas.append((page, dados, tabelas))
        for bloco in dados["blocks"]:
            for linha in bloco.get("lines", []):
                for span in linha["spans"]:
                    tamanhos[round(span["size"], 1)] += len(span["text"].strip())

    if not sum(tamanhos.values()):
        raise RuntimeError(
            "Este PDF não tem texto selecionável (provavelmente é uma digitalização/foto). "
            "Seria preciso OCR para extrair o texto."
        )

    # Palavras como o documento as escreve, para decidir hifens de fim de linha.
    vocabulario = set()
    for _, dados, _ in paginas:
        for bloco in dados["blocks"]:
            for linha in bloco.get("lines", []):
                texto = "".join(s["text"] for s in linha["spans"])
                vocabulario.update(p.lower() for p in re.findall(r"\w+(?:-\w+)*", texto))

    corpo = tamanhos.most_common(1)[0][0]
    # Tamanhos claramente maiores que o corpo do texto viram títulos (h1, h2, h3 do maior para o menor).
    maiores = sorted({t for t in tamanhos if t >= corpo * 1.15 and tamanhos[t] < sum(tamanhos.values()) * 0.3},
                     reverse=True)
    nivel = {t: min(i + 1, 3) for i, t in enumerate(maiores)}

    repetidos = _blocos_repetidos(paginas)
    letras = _itens_com_letra(
        [b for _, dados, _ in paginas for b in dados["blocks"] if id(b) not in repetidos]
    )

    def marcador_numerado(bloco, texto):
        m = _NUMBERED.match(texto)
        if m and m.group(1).isalpha() and (id(bloco), texto.strip()) not in letras:
            return None
        return m

    os.makedirs(media_dir, exist_ok=True)
    partes = []
    n_img = 0
    lista_aberta = None

    def fechar_lista():
        nonlocal lista_aberta
        if lista_aberta:
            partes.append(f"</{lista_aberta}>")
            lista_aberta = None

    for page, dados, tabelas in paginas:
        areas = [t.bbox for t in tabelas]
        tabelas_feitas = set()
        altura = page.rect.height
        for bloco in dados["blocks"]:
            bbox = bloco["bbox"]
            if id(bloco) in repetidos:
                continue

            idx = next((i for i, a in enumerate(areas) if _inside(bbox, a)), None)
            if idx is not None:
                if idx not in tabelas_feitas:
                    fechar_lista()
                    tabelas_feitas.add(idx)
                    partes.append(_table_html(tabelas[idx]))
                continue

            if bloco["type"] == 1:  # imagem
                if bloco.get("width", 0) < 24 or bloco.get("height", 0) < 24 or not bloco.get("image"):
                    continue
                fechar_lista()
                n_img += 1
                nome = f"imagem{n_img}.{bloco.get('ext', 'png')}"
                with open(os.path.join(media_dir, nome), "wb") as f:
                    f.write(bloco["image"])
                partes.append(f'<p><img src="{nome}" alt=""></p>')
                continue

            linhas = []
            tam_bloco = Counter()
            for linha in bloco.get("lines", []):
                conteudo = "".join(_span_html(s) for s in linha["spans"]).strip()
                if conteudo:
                    linhas.append(conteudo)
                for s in linha["spans"]:
                    tam_bloco[round(s["size"], 1)] += len(s["text"].strip())
            if not linhas:
                continue
            texto_puro = re.sub(r"<[^>]+>", "", " ".join(linhas)).strip()
            spans = [s for l in bloco["lines"] for s in l["spans"] if s["text"].strip()]

            # números de página sozinhos no topo ou no rodapé
            if re.fullmatch(r"(p[áa]gina\s*)?\d{1,4}(\s*(de|/)\s*\d{1,4})?", texto_puro, re.I) and (
                bbox[1] > altura * 0.88 or bbox[3] < altura * 0.12
            ):
                continue

            tamanho = tam_bloco.most_common(1)[0][0] if tam_bloco else corpo
            if tamanho in nivel and len(texto_puro) < 200:
                fechar_lista()
                h = nivel[tamanho]
                titulo = re.sub(r"</?strong>", "", _join_lines(linhas, vocabulario))
                partes.append(f"<h{h}>{titulo}</h{h}>")
                continue

            # bloco todo em fonte monoespaçada: código, com as linhas preservadas
            if spans and all(s["flags"] & 8 or "mono" in s["font"].lower() or "courier" in s["font"].lower()
                             for s in spans):
                fechar_lista()
                codigo = "\n".join(html.escape("".join(s["text"] for s in l["spans"])) for l in bloco["lines"])
                partes.append(f"<pre><code>{codigo}</code></pre>")
                continue

            # listas: cada linha que começa com marcador abre um item novo
            primeira = html.unescape(re.sub(r"<[^>]+>", "", linhas[0])).lstrip()
            numerada = marcador_numerado(bloco, primeira)
            if primeira.startswith(_BULLETS) or numerada:
                tipo = "ol" if numerada else "ul"
                if lista_aberta != tipo:
                    fechar_lista()
                    partes.append(f"<{tipo}>")
                    lista_aberta = tipo
                itens, atual = [], []
                for l in linhas:
                    puro = html.unescape(re.sub(r"<[^>]+>", "", l)).lstrip()
                    if (puro.startswith(_BULLETS) or marcador_numerado(bloco, puro)) and atual:
                        itens.append(atual)
                        atual = []
                    atual.append(l)
                itens.append(atual)
                for item in itens:
                    t = _join_lines(item, vocabulario)
                    t = re.sub(r"^(\s*(<[^>]+>)*\s*)([•◦▪‣●○■\-*·]|\d{1,3}[.)]|[a-zA-Z][.)])\s*", r"\1", t, count=1)
                    partes.append(f"<li>{t}</li>")
                continue

            fechar_lista()
            # uma nova fala (travessão depois do fim de uma frase) abre um novo parágrafo
            falas = [[linhas[0]]]
            for linha in linhas[1:]:
                anterior = re.sub(r"<[^>]+>", "", falas[-1][-1]).rstrip()
                inicio = re.sub(r"<[^>]+>", "", linha).lstrip()
                if inicio.startswith(("–", "—")) and anterior.endswith((".", "!", "?", ":", "…")):
                    falas.append([])
                falas[-1].append(linha)
            partes.extend(f"<p>{_join_lines(fala, vocabulario)}</p>" for fala in falas)
    fechar_lista()

    titulo = (doc.metadata or {}).get("title") or os.path.splitext(os.path.basename(path))[0]
    doc.close()
    return (f"<html><head><meta charset='utf-8'><title>{html.escape(titulo)}</title></head><body>\n"
            + "\n".join(partes) + "\n</body></html>")


# --------------------------------------------------------------------------- HTML -> PDF
_PDF_CSS = """
body {{ font-family: {fonte}; font-size: 11pt; line-height: 1.45; color: #1a1a1a; }}
h1 {{ font-size: 20pt; margin: 14pt 0 8pt 0; }}
h2 {{ font-size: 16pt; margin: 12pt 0 6pt 0; }}
h3 {{ font-size: 13pt; margin: 10pt 0 4pt 0; }}
h4, h5, h6 {{ font-size: 11pt; margin: 8pt 0 4pt 0; }}
p {{ margin: 0 0 7pt 0; text-align: justify; }}
li {{ margin: 0 0 3pt 0; }}
pre, code {{ font-family: monospace; font-size: 9.5pt; }}
pre {{ background-color: #f3f3f3; padding: 6pt; margin: 0 0 8pt 0; }}
blockquote {{ margin: 0 0 8pt 16pt; color: #444; }}
table {{ border-collapse: collapse; margin: 0 0 8pt 0; }}
th, td {{ border: 0.5pt solid #999; padding: 3pt 5pt; font-size: 10pt; }}
th {{ background-color: #eee; }}
a {{ color: #1a4d8f; }}
"""


def _limitar_imagens(html_txt, pasta, largura_util):
    """A PyMuPDF não reduz imagens largas sozinha: grava largura/altura nas que não cabem."""
    from PIL import Image

    def ajustar(m):
        tag, src = m.group(0), m.group(2)
        if re.search(r"\bwidth\s*=", tag):
            return tag
        caminho = os.path.join(pasta, src)
        try:
            with Image.open(caminho) as im:
                w, h = im.size
        except Exception:
            return tag
        w_pt, h_pt = w * 0.75, h * 0.75  # px -> pt a 96 dpi
        if w_pt > largura_util:
            h_pt = h_pt * largura_util / w_pt
            w_pt = largura_util
        return tag[:-1].rstrip("/ ") + f' width="{int(w_pt)}" height="{int(h_pt)}">'

    return re.sub(r'<img\b[^>]*\bsrc=(["\'])(?!data:|https?:)([^"\']+)\1[^>]*>', ajustar, html_txt)


def html_to_pdf(html_txt, pasta_recursos, destino, page_size="a4", fonte="serif"):
    margem = 56  # ~2 cm
    pagina = pymupdf.paper_rect(page_size)
    area = pagina + (margem, margem, -margem, -margem)
    html_txt = _limitar_imagens(html_txt, pasta_recursos, area.width)
    story = pymupdf.Story(
        html=html_txt, user_css=_PDF_CSS.format(fonte=fonte), archive=pymupdf.Archive(pasta_recursos),
    )
    writer = pymupdf.DocumentWriter(destino)
    mais = True
    try:
        while mais:
            dev = writer.begin_page(pagina)
            mais, _ = story.place(area)
            story.draw(dev)
            writer.end_page()
    except Exception:
        # solta o arquivo (no Windows, aberto não dá para apagar) sem esconder o erro original
        try:
            writer.close()
        except Exception:
            pass
        raise
    writer.close()


# --------------------------------------------------------------------------- conversão
def convert(input_path, fmt, make_output_path, pdf_page="a4", pdf_font="serif"):
    """Converte um arquivo. make_output_path(extensão) devolve o caminho de saída a usar.

    Retorna o caminho gravado. Erros sobem como exceção, para a interface mostrar o detalhe.
    """
    if fmt not in OUTPUT_FORMATS:
        raise ValueError(f"Formato de saída desconhecido: {fmt}")
    ext_in = os.path.splitext(input_path)[1].lower()
    leitor = INPUT_READERS.get(ext_in)
    if leitor is None:
        raise ValueError(f"Tipo de arquivo não suportado: {ext_in or '(sem extensão)'}")

    pasta_origem = os.path.dirname(os.path.abspath(input_path))
    titulo = os.path.splitext(os.path.basename(input_path))[0]

    with tempfile.TemporaryDirectory(prefix="conversor_textos_") as work:
        entrada = os.path.abspath(input_path)
        recursos = [pasta_origem]

        # 1) leva a entrada a algo que o pandoc leia
        if leitor == "pdf":
            midia = os.path.join(work, "pdf_media")
            entrada = os.path.join(midia, "pdf.html")
            conteudo = pdf_to_html(input_path, midia)
            with open(entrada, "w", encoding="utf-8") as f:
                f.write(conteudo)
            leitor = "html"
            recursos.insert(0, midia)
        elif leitor == "doc":
            entrada, leitor = _doc_to_docx(input_path, work)
        elif leitor in _TEXT_READERS:
            with open(input_path, "rb") as f:
                bruto = f.read()
            texto = _decode(bruto)
            if leitor == "txt":
                texto, leitor = _txt_to_html(texto), "html"
            elif texto.encode("utf-8") == bruto:
                texto = None  # já está em UTF-8: usa o original (alguns leitores, como o Typst,
                # procuram as imagens ao lado do próprio arquivo)
            if texto is not None:
                entrada = os.path.join(work, "entrada" + (".html" if leitor == "html" else ext_in))
                with open(entrada, "w", encoding="utf-8") as f:
                    f.write(texto)

        sep = ";" if sys.platform == "win32" else ":"
        comum = [entrada, "-f", leitor, "--resource-path", sep.join(recursos),
                 "--metadata", f"pagetitle={titulo}"]

        # 2) PDF: pandoc -> HTML (imagens extraídas na pasta temporária) -> PyMuPDF
        if fmt == "pdf":
            midia = os.path.join(work, "out")
            os.makedirs(midia, exist_ok=True)
            corpo = _pandoc(comum + ["-t", "html5", "--extract-media=."], cwd=midia).decode("utf-8")
            destino = make_output_path(".pdf")
            try:
                html_to_pdf(corpo, midia, destino, page_size=pdf_page, fonte=pdf_font)
            except Exception:
                if os.path.exists(destino):
                    os.remove(destino)
                raise
            return destino

        _, escritor, ext_out = OUTPUT_FORMATS[fmt]
        destino = make_output_path(ext_out)
        pasta_destino = os.path.dirname(destino)
        args = comum + ["-t", escritor]

        if fmt in _STANDALONE or fmt in _BINARY:
            args.append("--standalone")
        if fmt == "html":
            args.append("--embed-resources")
        if fmt in ("epub", "fb2"):
            args += ["--metadata", f"title={titulo}"]
        if fmt in ("txt", "md", "markdown_pandoc", "rst", "asciidoc", "org", "textile"):
            args.append("--wrap=none")  # não quebra parágrafos em linhas de 72 colunas
        if fmt in _MEDIA_FOLDER:
            pasta_midia = os.path.splitext(os.path.basename(destino))[0] + "_imagens"
            args.append(f"--extract-media={pasta_midia}")

        if fmt in _BINARY:
            _pandoc(args + ["-o", destino], cwd=pasta_destino)
        else:
            saida = _pandoc(args, cwd=pasta_destino)
            with open(destino, "wb") as f:
                f.write(saida)
        return destino
