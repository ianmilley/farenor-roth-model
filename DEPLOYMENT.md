# Farenor Roth Conversion Research Model — Production Candidate

Model version: 1.0-RC1  
Tax basis: 2026

## Local test

```powershell
python -m pip install -r requirements.txt
python app.py
```

Open `http://127.0.0.1:5000`. Health check: `/healthz`.

## Production architecture

Keep farenor.com as the existing static site and deploy this Flask model as a separate Python web service, ideally `model.farenor.com` or `tools.farenor.com`. Link to it from the Roth-conversion research article. This preserves the validated Python engine and avoids rewriting it in JavaScript.

Use Gunicorn in production; do not expose Flask's development server. The included `Procfile` and `render.yaml` are ready for a simple Render deployment.

## Final checks before public release

- Test current model in Chrome, Firefox, Edge, and mobile Safari/Chrome.
- Reconfirm 3–5 known scenarios using the full audit CSV.
- Confirm methodology and disclosure text.
- Keep `FLASK_DEBUG=0`.
- Use HTTPS.
- Do not persist or log user-entered financial inputs.
