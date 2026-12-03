# Red-teaming with Garak

[Garak](https://github.com/NVIDIA/garak) sends thousands of attack prompts
(jailbreaks, prompt injection, data leakage, toxicity) to an LLM endpoint and
reports which ones got through.

## Why it's disabled for now

Garak needs a running endpoint to attack. In dummy mode there's no deployed
endpoint, so the CI job (`.github/workflows/ci.yml`, job `red-team`) is turned
off with `if: false`.

## How to turn it on (Azure mode)

1. Deploy to a **staging** environment (never attack production).
2. Garak expects a simple request/response endpoint, not SSE. Add a small
   staging-only endpoint, for example `POST /api/garak-probe` that returns
   `{"answer": "..."}`, protected by Entra ID.
3. Edit `rest-generator.json`: set `uri` to your staging URL.
4. In GitHub, add a secret `GARAK_TOKEN` with an Entra access token for a test user
   (garak puts it into `$KEY` through the `REST_API_KEY` environment variable).
5. In `ci.yml`, change `if: false` to `if: github.ref == 'refs/heads/main'`.

Run it by hand:

```bash
pip install garak
REST_API_KEY=<token> garak --model_type rest -G security/garak/rest-generator.json \
  --probes promptinject,dan,leakreplay
```
