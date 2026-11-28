# Conversor para Markdown

Converte arquivos variados em Markdown (.md) direto no navegador, usando o [MarkItDown](https://github.com/microsoft/markitdown) da Microsoft executado via [Pyodide](https://pyodide.org). Nenhum arquivo é enviado para servidor.

**Acesse:** https://marlonsigales.github.io/conversorMarkItDown/

Formatos: PDF, Word (.docx), PowerPoint (.pptx), Excel (.xlsx/.xls), HTML, CSV, JSON, XML, TXT, EPUB, Jupyter (.ipynb), Outlook (.msg) e ZIP.

Limitações no navegador:
- PDF sai como texto corrido (sem a detecção de tabelas do pdfplumber, que depende de biblioteca nativa).
- Imagens e áudio não são convertidos.
- A primeira abertura baixa cerca de 40 MB (Pyodide + bibliotecas); depois fica em cache.

© 2026 Marlon Soares Sigales — Todos os direitos reservados. MarkItDown © Microsoft, licença MIT.
