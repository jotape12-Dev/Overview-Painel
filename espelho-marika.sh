#!/bin/bash
# Espelho da tela da Marika para o painel.
#
# Um terminal não lê a si mesmo, e o terminal "Painel" não está ligado à Marika. O terminal "Espelho"
# está ligado a ela: este script, rodando nele, grava a tela dela em espelho/marika.txt a cada 10 s.
# O coletor só aceita o arquivo se tiver menos de 60 s (IDADE_MAXIMA_ESPELHO_S em coletor).
#
# Uso (no terminal "Espelho"):   ./espelho-marika.sh [NOME]      (NOME padrão: Marika)
# Parar: Ctrl-C.

set -u
DIR="$(cd "$(dirname "$0")" && pwd)"
NOME="${1:-Marika}"
SLUG="$(printf '%s' "$NOME" | tr '[:upper:]' '[:lower:]')"
ALVO="$DIR/espelho/$SLUG.txt"
TRAVA="$DIR/espelho/.$SLUG.pid"
mkdir -p "$DIR/espelho"

if [ -f "$TRAVA" ] && kill -0 "$(cat "$TRAVA" 2>/dev/null)" 2>/dev/null; then
  echo "espelho-marika.sh: já está rodando (processo $(cat "$TRAVA"))." >&2
  exit 1
fi
echo $$ > "$TRAVA"
trap 'rm -f "$TRAVA" "$ALVO.tmp"; exit 0' INT TERM HUP

echo "Espelho de $NOME no ar: $ALVO a cada 10 s."
while true; do
  if maestri check "$NOME" > "$ALVO.tmp" 2>/dev/null && [ -s "$ALVO.tmp" ]; then
    mv -f "$ALVO.tmp" "$ALVO"
  fi
  sleep 10
done
