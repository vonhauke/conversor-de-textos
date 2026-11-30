"""Testes do motor: cada tipo de entrada para cada formato de saída, e os casos delicados."""

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pymupdf  # noqa: E402
from PIL import Image  # noqa: E402

import text_utils as tu  # noqa: E402

MARKDOWN = """# Relatório anual

Introdução com **negrito** e *itálico*. Ação, coração, ñ.

## Lista

- item um
- item dois

| A | B |
|---|---|
| 1 | x |

![figura](pic.png)
"""


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.mkdtemp()
        cls.entrada = os.path.join(cls.dir, "in")
        cls.saida = os.path.join(cls.dir, "out")
        os.makedirs(cls.entrada)
        os.makedirs(cls.saida)
        Image.new("RGB", (1600, 500), (200, 120, 40)).save(os.path.join(cls.entrada, "pic.png"))
        cls.md = os.path.join(cls.entrada, "doc.md")
        with open(cls.md, "w", encoding="utf-8") as f:
            f.write(MARKDOWN)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.dir, ignore_errors=True)

    def conv(self, origem, fmt, nome=None, **kw):
        nome = nome or f"{os.path.basename(origem)}__{fmt}"
        return tu.convert(origem, fmt, lambda ext: os.path.join(self.saida, nome + ext), **kw)

    def ler(self, path):
        with open(path, encoding="utf-8") as f:
            return f.read()


class Matriz(Base):
    def test_toda_entrada_para_toda_saida(self):
        # gera uma entrada de cada tipo a partir do markdown
        for fmt in ("docx", "odt", "rtf", "epub", "html", "pdf", "latex", "rst", "pptx",
                    "asciidoc", "org", "ipynb", "fb2", "typst"):
            tu.convert(self.md, fmt, lambda ext, f=fmt: os.path.join(self.entrada, f"gerado_{f}{ext}"))
        with open(os.path.join(self.entrada, "notas.txt"), "w", encoding="utf-8") as f:
            f.write("linha 1\nlinha 2\n\nparágrafo 2")
        with open(os.path.join(self.entrada, "tabela.csv"), "w", encoding="utf-8") as f:
            f.write("nome,idade\nAna,30\n")
        entradas = sorted(p for p in os.listdir(self.entrada) if tu.is_supported(p))
        self.assertGreaterEqual(len(entradas), 17)
        for e in entradas:
            for fmt in tu.OUTPUT_FORMATS:
                with self.subTest(entrada=e, saida=fmt):
                    out = self.conv(os.path.join(self.entrada, e), fmt)
                    self.assertTrue(out.endswith(tu.output_extension(fmt)))
                    self.assertGreater(os.path.getsize(out), 0)


class Casos(Base):
    def test_txt_em_windows_1252(self):
        p = os.path.join(self.entrada, "latin.txt")
        open(p, "wb").write("Olá, João.\nSegunda linha.".encode("cp1252"))
        texto = self.ler(self.conv(p, "txt"))
        self.assertIn("Olá, João.", texto)
        self.assertIn("\nSegunda linha.", texto)  # quebra de linha preservada

    def test_txt_utf16(self):
        p = os.path.join(self.entrada, "u16.txt")
        open(p, "wb").write("Coração".encode("utf-16"))
        self.assertIn("Coração", self.ler(self.conv(p, "md")))

    def test_txt_nao_vira_markdown(self):
        p = os.path.join(self.entrada, "estrelas.txt")
        open(p, "w", encoding="utf-8").write("2 * 3 * 4 = 24\n# não é título")
        html = self.ler(self.conv(p, "html"))
        self.assertNotIn("<em>", html)
        self.assertNotIn("<h1", html)

    def test_html_tem_imagens_embutidas(self):
        html = self.ler(self.conv(self.md, "html"))
        self.assertIn("data:image/png;base64", html)

    def test_markdown_extrai_imagens_do_docx(self):
        docx = self.conv(self.md, "docx", nome="para_md")
        md = self.conv(docx, "md", nome="de_docx")
        pasta = os.path.join(self.saida, "de_docx_imagens")
        self.assertTrue(os.path.isdir(pasta))
        self.assertIn("de_docx_imagens/", self.ler(md))

    def test_pdf_de_saida(self):
        pdf = self.conv(self.md, "pdf", pdf_page="letter", pdf_font="sans-serif")
        doc = pymupdf.open(pdf)
        self.assertAlmostEqual(doc[0].rect.width, 612, delta=1)
        texto = doc[0].get_text()
        self.assertIn("Relatório anual", texto)
        self.assertIn("coração", texto)
        self.assertEqual(len(doc[0].get_images()), 1)
        # a imagem larga foi reduzida para caber na página
        caixa = doc[0].get_image_rects(doc[0].get_images()[0][0])[0]
        self.assertLessEqual(caixa.x1, doc[0].rect.width - 50)

    def test_pdf_longo_tem_varias_paginas(self):
        p = os.path.join(self.entrada, "longo.md")
        open(p, "w", encoding="utf-8").write("\n\n".join(f"Parágrafo {i}. " * 20 for i in range(80)))
        self.assertGreater(pymupdf.open(self.conv(p, "pdf")).page_count, 5)

    def test_pdf_de_entrada_mantem_estrutura(self):
        pdf = self.conv(self.md, "pdf", nome="estrutura")
        md = self.ler(self.conv(pdf, "md", nome="estrutura_md"))
        self.assertIn("# Relatório anual", md)
        self.assertIn("## Lista", md)
        self.assertIn("**negrito**", md)
        self.assertIn("*itálico*", md)
        self.assertIn("- item um", md)
        self.assertIn("| A", md)
        self.assertIn("estrutura_md_imagens/imagem1.png", md)

    def test_pdf_escaneado_da_erro_claro(self):
        p = os.path.join(self.entrada, "scan.pdf")
        doc = pymupdf.open()
        page = doc.new_page()
        page.insert_image(page.rect, filename=os.path.join(self.entrada, "pic.png"))
        doc.save(p)
        with self.assertRaisesRegex(RuntimeError, "OCR"):
            self.conv(p, "txt")

    def test_docx_valido(self):
        out = self.conv(self.md, "docx")
        with zipfile.ZipFile(out) as z:
            self.assertIn("word/document.xml", z.namelist())
            self.assertIn("Relatório anual", z.read("word/document.xml").decode("utf-8"))

    @unittest.skipUnless(sys.platform == "darwin", "o .doc é lido pelo textutil do Mac")
    def test_doc_antigo(self):
        docx = self.conv(self.md, "docx", nome="base_doc")
        doc = os.path.join(self.entrada, "velho.doc")
        subprocess.run(["textutil", "-convert", "doc", docx, "-output", doc], check=True)
        md = self.ler(self.conv(doc, "md"))
        self.assertIn("Relatório anual", md)
        self.assertNotIn("Apple-tab-span", md)

    def test_doc_no_windows_sem_pywin32_orienta_a_salvar_como_docx(self):
        with mock.patch.object(tu.sys, "platform", "win32"), mock.patch.dict(sys.modules, {"win32com": None}):
            with self.assertRaises(RuntimeError) as erro:
                tu._doc_to_docx("velho.doc", self.saida)
        self.assertEqual(str(erro.exception), "Arquivos .doc (Word 97-2003) só podem ser lidos no Mac. "
                         "Abra o arquivo no Word ou no LibreOffice e salve como .docx.")

    def test_formato_desconhecido(self):
        with self.assertRaises(ValueError):
            self.conv(self.md, "exe")

    def test_erro_nao_deixa_arquivo(self):
        p = os.path.join(self.entrada, "ruim.docx")
        open(p, "wb").write(b"nada")
        with self.assertRaises(RuntimeError):
            self.conv(p, "pdf", nome="ruim_pdf")
        self.assertFalse(os.path.exists(os.path.join(self.saida, "ruim_pdf.pdf")))


class Portugues(Base):
    def corpo_do_pdf(self, linhas):
        doc = pymupdf.open()
        pagina = doc.new_page()
        # TextWriter grava Unicode; o insert_text trocaria o travessão por "·"
        escritor = pymupdf.TextWriter(pagina.rect)
        for i, texto in enumerate(linhas):
            escritor.append((72, 100 + 13 * i), texto, font=pymupdf.Font("helv"), fontsize=11)
        escritor.write_text(pagina)
        caminho = os.path.join(self.entrada, "pt.pdf")
        doc.save(caminho)
        with tempfile.TemporaryDirectory() as midia:
            return tu.pdf_to_html(caminho, midia).split("<body>")[1]

    def test_hifen_de_composto_e_mantido(self):
        self.assertEqual(tu._join_lines(["Seja bem-", "vindo"]), "Seja bem-vindo")
        self.assertEqual(tu._join_lines(["na segunda-", "feira"]), "na segunda-feira")
        self.assertEqual(tu._join_lines(["um p\u00e9-de-", "moleque"]), "um p\u00e9-de-moleque")

    def test_hifen_de_quebra_de_linha_e_removido(self):
        self.assertEqual(tu._join_lines(["a informa-", "\u00e7\u00e3o"]), "a informa\u00e7\u00e3o")

    def test_o_proprio_documento_decide_o_hifen(self):
        corpo = self.corpo_do_pdf(["O guarda-chuva novo ficou na sala. Pegue o guarda-", "chuva antes de sair."])
        self.assertIn("Pegue o guarda-chuva antes", corpo)

    def test_travessao_de_dialogo_nao_vira_lista(self):
        corpo = self.corpo_do_pdf(["\u2013 Vamos embora agora.", "\u2013 Ainda n\u00e3o."])
        self.assertNotIn("<li>", corpo)
        self.assertEqual(corpo.count("<p>\u2013 "), 2)

    def test_travessao_no_meio_da_frase_nao_quebra_o_paragrafo(self):
        corpo = self.corpo_do_pdf(["O plano, segundo o autor", "\u2013 e ningu\u00e9m discorda \u2013 vale."])
        self.assertEqual(corpo.count("<p>"), 1)


class PdfComErro(Base):
    def test_fecha_o_arquivo_e_mantem_o_erro_original(self):
        destino = os.path.join(self.saida, "falha.pdf")
        original = pymupdf.DocumentWriter
        fechados = []

        class Writer:
            def __init__(self, caminho):
                self.real = original(caminho)

            def __getattr__(self, nome):
                return getattr(self.real, nome)

            def close(self):
                fechados.append(True)
                self.real.close()

        with mock.patch.object(pymupdf, "DocumentWriter", Writer), \
                mock.patch.object(pymupdf.Story, "draw", side_effect=ValueError("falha ao desenhar")):
            with self.assertRaisesRegex(ValueError, "falha ao desenhar"):
                tu.html_to_pdf("<p>oi</p>", self.entrada, destino)
        self.assertEqual(fechados, [True])


class EstruturaDoPdf(Base):
    def corpo(self, *paginas):
        """Cada página é uma lista de (altura, texto)."""
        doc = pymupdf.open()
        for linhas in paginas:
            pagina = doc.new_page()
            for y, texto in linhas:
                pagina.insert_text((72, y), texto, fontsize=11)
        caminho = os.path.join(self.entrada, "estrutura.pdf")
        doc.save(caminho)
        with tempfile.TemporaryDirectory() as midia:
            return tu.pdf_to_html(caminho, midia).split("<body>")[1]

    def test_inicial_de_nome_nao_vira_lista(self):
        corpo = self.corpo([(200, "A. Silva escreveu o parecer sobre o caso.")])
        self.assertIn("<p>A. Silva escreveu", corpo)
        self.assertNotIn("<li>", corpo)

    def test_iniciais_fora_de_sequencia_nao_viram_lista(self):
        corpo = self.corpo([(200, "J. Souza abriu a reuniao."), (260, "M. Costa encerrou.")])
        self.assertNotIn("<li>", corpo)

    def test_letras_em_sequencia_continuam_sendo_lista(self):
        juntas = self.corpo([(200, "a) primeiro item"), (213, "b) segundo item")])
        separadas = self.corpo([(200, "A. primeiro item"), (260, "B. segundo item")])
        for corpo in (juntas, separadas):
            self.assertEqual(corpo.count("<li>"), 2)
            self.assertIn("<li>primeiro item</li>", corpo)

    def paginas_com_margens(self, n):
        return [[(40, "Relatorio Interno - Confidencial"), (200, f"Corpo exclusivo {'abcdefgh'[i]} do texto."),
                 (800, f"Empresa Exemplo - folha {i + 1}")] for i in range(n)]

    def test_cabecalho_e_rodape_repetidos_aparecem_uma_vez(self):
        corpo = self.corpo(*self.paginas_com_margens(4))
        self.assertEqual(corpo.count("Relatorio Interno"), 1)
        self.assertEqual(corpo.count("Empresa Exemplo"), 1)
        self.assertEqual(corpo.count("Corpo exclusivo"), 4)

    def test_frase_repetida_no_meio_da_pagina_fica(self):
        corpo = self.corpo(*[[(400, "Assinatura do responsavel")]] * 3)
        self.assertEqual(corpo.count("Assinatura do responsavel"), 3)

    def test_texto_de_margem_que_nao_se_repete_fica(self):
        corpo = self.corpo([(40, "Introducao ao tema")], [(40, "Metodo adotado")], [(40, "Resultados obtidos")])
        for titulo in ("Introducao ao tema", "Metodo adotado", "Resultados obtidos"):
            self.assertIn(titulo, corpo)


if __name__ == "__main__":
    unittest.main()
