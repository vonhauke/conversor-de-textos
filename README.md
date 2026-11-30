# Conversor de Textos

Aplicativo de janela (Windows e Mac) que converte vários documentos de uma vez, de qualquer formato para qualquer
formato: **DOCX, PDF, Markdown, HTML, ODT, RTF, EPUB, TXT** e mais uma dúzia de formatos menos comuns. É o irmão do
Conversor de Imagens e do Conversor de Vídeos, com o mesmo visual. O motor é o [pandoc](https://pandoc.org/)
(que já vem embutido, não precisa instalar), com a [PyMuPDF](https://pymupdf.readthedocs.io/) para ler e gerar PDF.

- Interface escura feita com [CustomTkinter](https://github.com/TomSchimansky/CustomTkinter) (grafite, marfim e âmbar)
- Conversão em lote: arraste documentos **ou pastas inteiras** (com subpastas) e clique em **Converter tudo**
- Mantém títulos, negrito/itálico, listas, tabelas, links e **imagens** sempre que o formato de destino aceita
- **PDF de entrada:** reconstrói títulos, parágrafos, listas, tabelas e imagens (não é só "copiar o texto")
- **PDF de saída:** sem precisar de LaTeX nem Word; escolha página A4 ou Carta e fonte serifada ou sem serifa
- Arquivos `.txt` em codificações antigas do Windows (acentos "quebrados") são lidos corretamente
- **Converte só o que falta:** clicar de novo em **Converter** só processa os arquivos novos ou que deram erro.
  Trocar o formato, as opções do PDF ou a pasta libera tudo para converter de novo
- **Lembra suas escolhas:** formato, opções do PDF e pasta de destino voltam como estavam da última vez
- Em caso de erro, o botão **ver detalhes** mostra o motivo
- Os arquivos convertidos são salvos como `nome_convertido.formato`, sem sobrescrever os originais nem conversões anteriores

## Baixar e usar

Abra a página de [**Releases**](https://github.com/vonhauke/conversor-de-textos/releases/latest) e baixe o arquivo do seu computador:

| Computador | Arquivo |
|------------|---------|
| Windows | `ConversorDeTextos-Windows.exe` |
| Mac com chip Apple (M1, M2, M3, M4) | `ConversorDeTextos-Mac-AppleSilicon.zip` |
| Mac com processador Intel (antes de 2020) | `ConversorDeTextos-Mac-Intel.zip` |

Não precisa instalar nada: o pandoc e todo o resto já vão dentro do app.

> **Windows:** na primeira vez, o Windows pode mostrar um aviso azul (SmartScreen), porque o programa não é assinado.
> Clique em **Mais informações → Executar assim mesmo**.
>
> **Mac:** descompacte o `.zip` e arraste o app para Aplicativos. Na primeira vez, clique com o botão direito → **Abrir**,
> ou vá em Ajustes do Sistema → Privacidade e Segurança → **Abrir Mesmo Assim**.

## Formatos

| Entrada | Saída |
|---------|-------|
| `.docx` `.doc`* `.odt` `.rtf` `.pdf` `.epub` | **TXT, MD, HTML, DOCX, ODT, RTF, PDF, EPUB** (botões principais) |
| `.md` `.markdown` `.txt` `.html` `.htm` | No menu **Outros**: PowerPoint (`.pptx`), LaTeX, reStructuredText, |
| `.pptx` `.xlsx` `.csv` `.tsv` `.ipynb` | AsciiDoc, Org-mode, Typst, MediaWiki, DokuWiki, Textile, Jira, BBCode, |
| `.tex` `.rst` `.org` `.adoc` `.typ` `.wiki` `.textile` `.fb2` `.xml` (DocBook) `.opml` `.djot` | FictionBook, DocBook, Jupyter e Markdown do pandoc |

\* `.doc` (Word 97-2003): no Mac é lido pelo próprio sistema; no Windows, abra no Word ou LibreOffice e salve
como `.docx`.

### Como cada formato é gravado

| Formato | Observações |
|---------|-------------|
| TXT | Texto puro em UTF-8, um parágrafo por linha (sem quebrar em 72 colunas) |
| MD | Markdown no padrão do GitHub. As imagens vão para a pasta `nome_convertido_imagens` ao lado |
| HTML | Página completa, com as imagens **embutidas** (um arquivo só, abre em qualquer lugar) |
| DOCX / ODT / RTF | Abrem no Word, LibreOffice, Pages e Google Docs |
| PDF | Margens de 2 cm; imagens largas são reduzidas para caber na página |
| EPUB | Livro digital (EPUB 3), com o nome do arquivo como título |
| PPTX | Cada título vira um slide |
| LaTeX, RST, AsciiDoc, Org, wikis... | Texto; imagens numa pasta `_imagens` ao lado, como no MD |

### Limites

- **PDF escaneado** (foto/digitalização, sem texto selecionável) não tem texto para extrair: precisaria de OCR. O app avisa.
- Na leitura de PDF, cabeçalhos e rodapés repetidos aparecem só uma vez, e uma letra com ponto (`A.`) só vira
  item de lista quando há a letra seguinte logo depois.
- A leitura de PDF é uma reconstrução: PDFs com várias colunas ou diagramação complexa podem sair com a ordem dos
  blocos trocada. Documentos simples (relatórios, artigos, apostilas) saem bem.
- PDF protegido por senha não é aberto.

## Rodar pelo código-fonte

Precisa de Python 3.10+.

```
pip install -r requirements.txt
python main.py
```

## Como usar

1. **Arraste documentos ou pastas** para a janela, ou clique em **+ Adicionar arquivos** (ou na área pontilhada).
2. Escolha o formato em **Converter para** (os menos comuns ficam em **Outros**). Para PDF, escolha também a
   página e a fonte.
3. Se quiser, troque a pasta em **Salvar em** (padrão: cada arquivo é salvo na própria pasta). A pasta escolhida
   fica guardada para as próximas vezes; **Usar pasta do arquivo** volta ao padrão.
4. Clique em **Converter tudo**.

As escolhas ficam em `%APPDATA%\Conversor de Textos\config.json` (Windows) ou
`~/Library/Application Support/Conversor de Textos/config.json` (Mac).

## Testes

```
python -m unittest discover -s tests -v
```

`tests/test_text_utils.py` converte cada tipo de entrada para cada formato de saída (cerca de 400 combinações) e
cobre os casos delicados (codificações, PDF de entrada e saída, imagens, `.doc`, erros). `tests/test_app.py` abre a
janela escondida e roda lotes completos (só o que falta, conversão em paralelo, cancelar, escolhas lembradas).
Leva cerca de 30 segundos.

## Gerar o .exe (Windows)

```
pip install pyinstaller==6.22.3 -r requirements.txt
python build_exe.py
```

O executável sai em `dist/`, em um único arquivo (o pandoc vai dentro).

## Gerar o .app (Mac)

Só funciona rodando no próprio Mac (o PyInstaller não faz build cruzado).

```
cd mac
pip3 install pyinstaller==6.22.3 -r ../requirements.txt
python3 build_mac.py
```

O app é copiado para a pasta Aplicativos.

## Builds automáticos

A cada envio para o GitHub, o Actions gera o `.exe` (Windows) e o `.app` (Mac Apple Silicon e Intel).
Para baixar: aba **Actions** → clique na execução → **Artifacts** (ficam 30 dias).

> O app do Mac não é assinado pela Apple. Na primeira vez, clique com o botão direito → **Abrir**,
> ou vá em Ajustes do Sistema → Privacidade e Segurança → **Abrir Mesmo Assim**.

## Estrutura

| Arquivo | Função |
|---------|--------|
| `main.py` | Interface gráfica (CustomTkinter) e controle da fila |
| `text_utils.py` | Motor: prepara a entrada, chama o pandoc, lê PDF e gera PDF |
| `build_exe.py` | Gera o `.exe` (Windows) |
| `mac/build_mac.py` | Gera o `.app` (Mac) |
| `tests/` | Testes automáticos |
| `icone_conversor.png` / `.ico` / `.icns` | Ícone do app |
