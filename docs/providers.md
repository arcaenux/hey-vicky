# AI providers

Vicky works with any service that accepts OpenAI-style chat requests. Everything is set in `.env`.

## The order

`PROVIDER_ORDER` is a list. She tries the first entry, and moves on if it fails or is too busy:

```sh
PROVIDER_ORDER=groq:openai/gpt-oss-120b,groq:openai/gpt-oss-20b,gemini
```

An entry is `name` or `name:model`. Entries without a key are skipped. `MEMORY_PROVIDER_ORDER` works the same way for the
work she does in the background: summaries and facts.

To see which providers are ready (your keys aren't shown):

```sh
uv run python -m vicky.config
```

## Add another one

Choose a name, for example `MYAI`, and add three lines to `.env`:

```sh
MYAI_API_KEY=your-key
MYAI_BASE_URL=https://api.example.com/v1
MYAI_MODEL=the-model-name
```

Then put `myai` in `PROVIDER_ORDER`.

## A model on your own computer

Programs such as [Ollama](https://ollama.com) offer the same kind of address. Then your conversations never leave your
computer:

```sh
PROVIDER_ORDER=ollama
MEMORY_PROVIDER_ORDER=ollama
OLLAMA_API_KEY=not-needed
OLLAMA_BASE_URL=http://localhost:11434/v1
OLLAMA_MODEL=the-model-you-installed
REASONING_EFFORT=
```

Choose a model that can use tools, or she can't set reminders or search. This setup hasn't been tested yet.

## Good to know

- Free plans have limits per minute and per day. When one is reached, that entry rests and she uses the next one.
- `REASONING_EFFORT=low` keeps her answers quick. Leave it empty if a model doesn't accept it.
