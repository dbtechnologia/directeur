# Assistentes no Directeur

## Ferramentas automáticas (offline)

Menu **Assistentes**:

- **Detectar cenas → marcadores**: analisa os vídeos da V1 e põe um marcador em cada troca
  de cena.
- **Detectar cenas → cortar a V1**: em vez de marcar, corta o clipe nas trocas de cena.
- **Remover silêncios do clipe selecionado**: corta e remove os trechos silenciosos (acima
  de 0,6 s), deixando uma pequena folga nas bordas. A operação pode ser desfeita.
- **Legendas automáticas da fala**: transcreve com o whisper.cpp, que roda no próprio
  computador, e cria legendas na trilha T. Para isso, instale o whisper.cpp e coloque um
  modelo `ggml-*.bin` em `~/.local/share/directeur/models`.

## Conectar um assistente do sistema

Qualquer programa pode virar um assistente do Directeur, incluindo os assistentes de IA do pouOS.
Basta um manifesto JSON numa destas pastas:
- `~/.local/share/directeur/assistants/`
- `/usr/local/share/directeur/assistants/`
- `/usr/share/directeur/assistants/`

```json
{
  "name": "Nome do assistente",
  "command": ["programa", "--directeur"],
  "description": "O que ele faz (aparece no diálogo de pedido)",
  "capabilities": ["chat", "edit"],
  "online": false
}
```

O Directeur executa `command` e envia pela entrada padrão:

```json
{"version": 1, "action": "request", "project": { ... projeto inteiro ... },
 "selection": ["id-do-clipe"], "playhead": 12.5, "prompt": "texto digitado pelo usuário"}
```

O assistente responde pela saída padrão:

```json
{"message": "Texto mostrado ao usuário", "project": { ... projeto alterado (opcional) ... }}
```

Se vier `project`, o Directeur aplica as mudanças como uma edição comum, que dá para desfazer
com Ctrl+Z. O formato do projeto é o mesmo dos arquivos `.directeur`, em JSON legível.
