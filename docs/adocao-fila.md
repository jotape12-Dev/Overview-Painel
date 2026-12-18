# Adoção da fila de produção (aplicar só depois que o JP aprovar a tela)

Nada abaixo foi aplicado: os arquivos do playbook ficam fora deste checkout.

1. Levar o branch `feat/fila-producao` para o checkout em execução e reiniciar o coletor.
2. Em `.maestri/playbook/alocacao.md`, trocar as linhas de fila e de estado das entregas por:
   > Fila e etapas de produção técnica: `Overview-Painel/painel-fila listar` (arquivo `Overview-Painel/fila.json`). Não anotar a fila aqui.
3. Em `.maestri/playbook/decisoes.md`, acrescentar:
   > ## <data> — fila de produção no painel
   > Decisão do JP (05/12; adoção em <data>). O `fila.json`, editado pelo `painel-fila`, é o único registro de fila e etapas técnicas: o CPO mantém a ordem, o CTO as etapas, a cada despacho ou passagem de etapa. Substitui a missão por agente (`painel-missao`) para trabalho técnico e as linhas de fila em `alocacao.md`. A divisão CPO/CTO é convenção: o comando não identifica quem o chama.
4. Limpar as missões técnicas antigas (`./painel-missao "<agente>" --limpar`): elas continuam aparecendo para quem não tem etapa em andamento na fila.
5. No checkout em execução, o `coletor` tem uma mudança sem commit (nomes entre workspaces) que este branch não inclui: commitá-la antes do merge, ou o git recusa o merge.
6. Criar a fila real no checkout em execução (`fila.json` não vai pelo git).

## Ver a tela num portal (sem tocar no painel em execução)

Neste checkout:

```bash
PAINEL_QUADRO="$PWD/../Overview-Painel/quadro.json" ./coletor --porta 7431 --sem-contas --estado /tmp/estado-fila.json
maestri portal create "file://$PWD/publico/index.html" "Fila-producao" --size 1100x760
```

O quadro do painel em execução é só lido: como `PAINEL_QUADRO` aponta para fora desta pasta, o coletor da prévia não abre o `/refresh` e o botão "atualizar tudo" fica desligado. Recarregar portais abertos antes dessa mudança, porque a página antiga chama a porta 7420. Na adoção, reiniciar o coletor (sem isso o botão fica desligado) e conferir que o terminal do painel não define `PAINEL_QUADRO` para outra pasta. Parar o coletor com Ctrl-C. Terminais sem corda com quem roda o coletor aparecem como "sem leitura", e aí o aviso de ocioso não dispara.
