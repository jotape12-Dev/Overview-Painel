#!/bin/bash
# Comando do terminal "Painel": mantém o coletor do painel dos Vingadores no ar.
#
# O coletor lê as telas a cada 20 segundos e os PRs a cada 3 minutos, e grava publico/dados.json
# e publico/dados.js. Se ele cair, este script sobe de novo. Nenhuma IA participa.
#
# Não há servidor: a página abre por file:// (testado no portal do Maestri em 01/10/2026) e lê o
# dados.js que fica ao lado dela. Nada escuta em porta nenhuma.
#
# Uso:
#   painel.sh                 sobe o coletor e fica no ar (Ctrl-C para parar)
#   painel.sh --sem-gh        idem, sem consultar o GitHub
#   painel.sh --telas <pasta> idem, lendo telas salvas em arquivo (teste)
# As opções vão direto para o coletor: veja `coletor --help`.
#
# Rode num terminal conectado aos 13 (os 12 Vingadores e o Nick Fury): o `maestri check` só lê
# quem está conectado a este terminal.

set -u

DIR="$(cd "$(dirname "$0")" && pwd)"
PY="$(command -v python3 || echo /usr/bin/python3)"
TRAVA="$DIR/.painel.pid"
ESPERA=3    # segundos antes de subir o coletor de novo

case "${1:-}" in
  -h|--help|--ajuda) sed -n '2,17p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
esac

if [ -f "$TRAVA" ] && kill -0 "$(cat "$TRAVA" 2>/dev/null)" 2>/dev/null; then
  echo "painel.sh: o painel já está rodando (processo $(cat "$TRAVA")). Pare aquele antes de subir outro." >&2
  exit 1
fi
echo $$ > "$TRAVA"

filho=""
encerrar() {
  [ -n "$filho" ] && kill "$filho" 2>/dev/null
  rm -f "$TRAVA"
  echo
  echo "$(date '+%H:%M:%S')  painel parado. A página vai avisar que os dados estão velhos."
  exit 0
}
trap encerrar INT TERM HUP

# Descobre o socket do Maestri. O nome muda a cada vez que o Maestri reinicia (maestri-<hash>).
achar_socket() {
  if [ -n "${MAESTRI_SOCKET:-}" ] && [ -S "$MAESTRI_SOCKET" ]; then return 0; fi
  unset MAESTRI_SOCKET
  for s in "${TMPDIR:-/tmp}"/maestri-*/maestri.sock /tmp/maestri-*/maestri.sock; do
    if [ -S "$s" ]; then
      export MAESTRI_SOCKET="$s"
      return 0
    fi
  done
  return 1
}
achar_socket

if ! command -v maestri >/dev/null 2>&1 && [ -n "${MAESTRI_CLI:-}" ] && [ -x "$MAESTRI_CLI" ]; then
  export PATH="$(dirname "$MAESTRI_CLI"):$PATH"
fi

command -v maestri >/dev/null 2>&1 || echo "painel.sh: aviso: maestri não está no PATH; todos vão aparecer como \"sem leitura\"." >&2

echo "Painel dos Vingadores no ar."
echo "  página:  file://$DIR/publico/index.html"
echo "  quadro:  $DIR/painel-missao e $DIR/painel-pendencia"
echo

while true; do
  achar_socket || echo "$(date '+%H:%M:%S')  Maestri sem socket; o coletor sobe e vai mostrar \"sem leitura\" até ele voltar." >&2
  socket_do_filho="${MAESTRI_SOCKET:-}"
  "$PY" "$DIR/coletor" "$@" &
  filho=$!
  # Vigia: se o Maestri reiniciou e o socket usado pelo coletor sumiu, derruba o coletor para subir com o socket novo.
  while kill -0 "$filho" 2>/dev/null; do
    sleep 10
    if [ -n "$socket_do_filho" ] && [ ! -S "$socket_do_filho" ]; then
      echo "$(date '+%H:%M:%S')  o socket do Maestri sumiu; reiniciando o coletor." >&2
      kill "$filho" 2>/dev/null
    fi
  done
  wait "$filho"
  codigo=$?
  filho=""
  unset MAESTRI_SOCKET
  echo "$(date '+%H:%M:%S')  o coletor caiu (saída $codigo). Subindo de novo em $ESPERA s." >&2
  sleep "$ESPERA"
done
