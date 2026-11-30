# Mika

## Run locally

Requires Python 3.12+.

```bash
python -m venv .venv
.venv\Scripts\activate            # Windows
# source .venv/bin/activate       # macOS / Linux

pip install -r requirements.txt
python manage.py migrate
python manage.py seed_demo
python manage.py runserver
```

## Demo accounts

| user    | password     |
|---------|--------------|
| `piter` | `mika12345`  |
| `sara`  | `mika12345`  |
| `ahmed` | `mika12345`  |
| `mei`   | `mika12345`  |
| `tun`   | `mika12345`  |

`piter` is the project owner and a superuser, so `/admin/` works out of the box.
All demo accounts are pre-verified: they log in with a password only, no email
code.




