# baixatube — download de vídeos do YouTube

Interface gráfica em Python ([CustomTkinter](https://customtkinter.tomschimansky.com))
sobre o [yt-dlp](https://github.com/yt-dlp/yt-dlp), com tema claro/escuro e layout
que se adapta à largura da janela.

## Baixar e instalar

Pegue o instalador `.msi` na página de
[Releases](https://github.com/Cassio-Arapiun/baixatube/releases) (Windows 10 ou 11, 64 bits).

## Recursos

- Pesquisa por nome ou link colado, com miniaturas.
- Vídeo (mp4, mkv, webm) e áudio (mp3, m4a, opus, flac, wav).
- Playlists em uma pasta própria, com o progresso de cada vídeo.
- Aviso quando o arquivo já foi baixado.

## Como usar

Dê dois cliques em `iniciar.bat` (depois de preparar o ambiente, veja
[Instalação](#instalação-em-outro-computador)).

As imagens originais ficam em `assets/`. As versões usadas pelo programa (tela de abertura
e ícone) ficam em `src/youtube/assets/`; trocar uma original não as atualiza sozinho.

Depois de abrir:

1. Cole o link e, se quiser, clique em **Analisar** para ver as qualidades daquele vídeo.
   Ou digite o nome do vídeo e escolha um dos resultados da pesquisa.
2. Escolha **Vídeo** ou **Somente áudio**, o formato e a qualidade ou taxa.
3. Escolha a pasta e clique em **Baixar**.

## Opções

| Tipo  | Formatos                             | Ajuste                    |
|-------|--------------------------------------|---------------------------|
| Vídeo | mp4, mkv, webm                       | Melhor ou até N pixels    |
| Áudio | mp3, m4a, opus, flac, wav, original  | 128–320 kbps (mp3/m4a/opus) |

- Se a qualidade pedida não existir, é baixada a mais próxima disponível.
- O áudio do YouTube já vem comprimido: 320 kbps, FLAC ou WAV não melhoram o som,
  só aumentam o arquivo.
- Em MP4, resoluções acima de 1080p costumam vir em VP9/AV1, que alguns players
  antigos não abrem.

## Instalação em outro computador

Requer Python 3.15 e, para o YouTube, [Node.js](https://nodejs.org) ou Deno.

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -e .
```

Com [uv](https://docs.astral.sh/uv/): `uv run youtube`.

O FFmpeg do sistema é usado se existir; senão, o que vem com `imageio-ffmpeg`.

## Se parar de funcionar

O YouTube muda com frequência. Atualize o yt-dlp:

```powershell
.\.venv\Scripts\python -m pip install -U "yt-dlp[default]"
```

Baixe apenas conteúdo que você tem o direito de baixar.

## Gerar o instalador (.msi)

```powershell
.\.venv\Scripts\python -m pip install cx_Freeze deno
.\.venv\Scripts\python instalador\setup_msi.py bdist_msi
```

O arquivo sai em `dist/`. Ele já leva Python, bibliotecas, FFmpeg e Deno, e funciona em
Windows 10 ou 11 de 64 bits, instalando só para o usuário atual (sem senha de administrador).

- A cada nova versão, aumente `VERSION` em `instalador/setup_msi.py`.
- O yt-dlp fica congelado no instalador. Se o YouTube mudar e os downloads falharem,
  atualize o yt-dlp, aumente a versão, gere outro MSI e reinstale.
- O FFmpeg incluído é GPL: ao distribuir o instalador, respeite essa licença.

## Como contribuir

1. Faça um fork e crie uma branch para a sua mudança.
2. Teste rodando o programa (`iniciar.bat` ou `uv run youtube`).
3. Abra um pull request explicando o que mudou e por quê.

Problemas e sugestões podem ser registrados nas
[issues](https://github.com/Cassio-Arapiun/baixatube/issues).

## Licença

[MIT](LICENSE) © 2026 Cássio Arapiun. As contribuições enviadas entram sob a mesma licença.

O FFmpeg incluído no instalador tem licença própria (GPL).
