"""Testes da janela: abrem o app de verdade (escondido) e rodam lotes completos."""

import json
import os
import shutil
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import main  # noqa: E402


class AppBase(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.saida = os.path.join(self.dir, "saida")
        os.makedirs(self.saida)
        self._config_original = main.CONFIG_PATH
        main.CONFIG_PATH = os.path.join(self.dir, "config", "config.json")
        self.app = self.novo_app()

    def tearDown(self):
        try:
            self.app.destroy()
        except Exception:
            pass
        main.CONFIG_PATH = self._config_original
        shutil.rmtree(self.dir, ignore_errors=True)

    def novo_app(self):
        app = main.App()
        app.withdraw()
        return app

    def textos(self, n, pasta="", nome="texto"):
        destino = os.path.join(self.dir, pasta)
        os.makedirs(destino, exist_ok=True)
        paths = []
        for i in range(n):
            p = os.path.join(destino, f"{nome}{i if nome == 'texto' else ''}.md")
            with open(p, "w", encoding="utf-8") as f:
                f.write(f"# Documento {i}\n\nOlá, **mundo** número {i}.\n")
            paths.append(p)
        return paths

    def converter(self, timeout=120):
        self.app.pasta_escolhida = self.saida
        self.app._start_batch()
        fim = time.time() + timeout
        while self.app._converting and time.time() < fim:
            self.app.update()
            time.sleep(0.01)
        self.app.update()
        self.assertFalse(self.app._converting, "o lote não terminou")

    def status(self):
        return [f["status"] for f in self.app.files]

    def saidas(self):
        return sorted(os.listdir(self.saida))


class SoOQueFalta(AppBase):
    def test_segundo_clique_nao_reconverte(self):
        self.app._add_paths(self.textos(3))
        self.converter()
        self.assertEqual(len(self.saidas()), 3)
        self.assertEqual(self.app.convert_btn.cget("state"), "disabled")
        self.converter()
        self.assertEqual(len(self.saidas()), 3)

    def test_arquivo_novo_converte_so_ele(self):
        self.app._select_format("docx")
        self.app._add_paths(self.textos(2))
        self.converter()
        self.app._add_paths(self.textos(1, "outra", nome="novo"))
        self.assertEqual(self.app.convert_btn.cget("text"), "Converter 1 restante(s)")
        self.converter()
        self.assertEqual(self.saidas(), ["novo_convertido.docx", "texto0_convertido.docx",
                                         "texto1_convertido.docx"])

    def test_trocar_formato_permite_converter_de_novo(self):
        self.app._add_paths(self.textos(2))
        self.converter()
        self.app._select_format("html")
        self.assertEqual(self.status(), [main.STATUS_PENDENTE] * 2)
        self.converter()
        self.assertEqual(len([s for s in self.saidas() if s.endswith(".html")]), 2)

    def test_trocar_opcao_do_pdf_tambem(self):
        self.app._select_format("pdf")
        self.app._add_paths(self.textos(1))
        self.converter()
        self.app.pdf_page.set("Carta")
        self.assertEqual(self.status(), [main.STATUS_PENDENTE])

    def test_arquivo_com_erro_e_tentado_de_novo(self):
        ruim = os.path.join(self.dir, "quebrado.docx")
        open(ruim, "wb").write(b"isto nao e um docx")
        self.app._add_paths(self.textos(2) + [ruim])
        self.converter()
        self.assertEqual(self.status().count(main.STATUS_ERRO), 1)
        self.assertTrue(self.app.files[2]["log"])
        shutil.copy(os.path.join(self.saida, "texto0_convertido.docx"), ruim)  # consertado
        self.converter()
        self.assertEqual(self.status(), [main.STATUS_CONCLUIDO] * 3)


class Formatos(AppBase):
    def test_menu_outros_escolhe_formato(self):
        rotulo = main.tu.OUTPUT_FORMATS["latex"][0]
        self.app.outros_menu._command(rotulo)
        self.assertEqual(self.app.output_format.get(), "latex")
        self.assertEqual(self.app.outros_label.get(), rotulo)
        self.app._select_format("md")
        self.assertEqual(self.app.outros_label.get(), "Outros")

    def test_painel_pdf_so_aparece_no_pdf(self):
        self.app._select_format("pdf")
        self.assertTrue(self.app.pdf_panel.winfo_manager())
        self.app._select_format("docx")
        self.assertFalse(self.app.pdf_panel.winfo_manager())

    def test_pasta_ignora_arquivos_de_bloqueio_do_office(self):
        pasta = os.path.join(self.dir, "docs")
        self.textos(2, "docs")
        open(os.path.join(pasta, "~$texto0.docx"), "wb").write(b"lock")
        open(os.path.join(pasta, "foto.png"), "wb").write(b"png")
        self.app._add_paths([pasta])
        self.assertEqual(len(self.app.files), 2)


class Paralelo(AppBase):
    def test_nomes_iguais_em_paralelo_nao_se_sobrescrevem(self):
        paths = []
        for i in range(12):
            paths += self.textos(1, f"pasta{i}", nome="igual")
        self.app._add_paths(paths)
        self.converter()
        self.assertEqual(len(self.saidas()), 12)
        self.assertEqual(self.status(), [main.STATUS_CONCLUIDO] * 12)

    def test_cancelar_nao_deixa_nada_pela_metade(self):
        self.app._add_paths(self.textos(20))
        self.app.pasta_escolhida = self.saida
        self.app._start_batch()
        self.app._cancel_batch()
        fim = time.time() + 120
        while self.app._converting and time.time() < fim:
            self.app.update()
            time.sleep(0.01)
        self.app.update()
        st = self.status()
        self.assertNotIn(main.STATUS_CONVERTENDO, st)
        self.assertNotIn(main.STATUS_PENDENTE, st)
        self.assertEqual(st.count(main.STATUS_CONCLUIDO), len(self.saidas()))


class LembraEscolhas(AppBase):
    def test_escolhas_voltam_ao_reabrir(self):
        self.app._select_format("pdf")
        self.app.pdf_page.set("Carta")
        self.app.pdf_font.set("Sem serifa")
        self.app.pasta_escolhida = self.saida
        self.app._fechar()
        self.app = self.novo_app()
        self.assertEqual(self.app.output_format.get(), "pdf")
        self.assertEqual(self.app.pdf_page.get(), "Carta")
        self.assertEqual(self.app.pdf_font.get(), "Sem serifa")
        self.assertEqual(self.app._pasta_saida(), self.saida)

    def test_config_corrompida_usa_padroes(self):
        os.makedirs(os.path.dirname(main.CONFIG_PATH), exist_ok=True)
        with open(main.CONFIG_PATH, "w") as f:
            f.write("{nao e json")
        self.app.destroy()
        self.app = self.novo_app()
        self.assertEqual(self.app.output_format.get(), "docx")

    def test_valores_invalidos_sao_ignorados(self):
        os.makedirs(os.path.dirname(main.CONFIG_PATH), exist_ok=True)
        with open(main.CONFIG_PATH, "w") as f:
            json.dump({"formato": "exe", "pdf_pagina": "A0", "pdf_fonte": 3}, f)
        self.app.destroy()
        self.app = self.novo_app()
        self.assertEqual(self.app.output_format.get(), "docx")
        self.assertEqual(self.app.pdf_page.get(), "A4")
        self.assertEqual(self.app.pdf_font.get(), "Serifada")


if __name__ == "__main__":
    unittest.main()
