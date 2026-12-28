# Relay

Grid-India's website refuses connections from outside India, including GitHub's machines. This small
function runs on Vercel's servers in Mumbai (`bom1`) and passes two kinds of request through:

- `GET /api/psp?action=list&fy=2026-27&month=12` lists a month's daily reports
- `GET /api/psp?action=file&path=files/grdw/…_NLDC_PSP_….xls` fetches one report

Everything else is refused. It needs a secret key in the `x-relay-key` header, so only this project
can use it, and it stores nothing.

To set up your own copy, run these in this folder:

```
npx vercel link
npx vercel env add RELAY_KEY production
npx vercel deploy --prod
```

Then save the address and the key as the GitHub secrets `RELAY_URL` and `RELAY_KEY`.

Tests: `node --test relay.test.mjs`. Add `LIVE=1` to fetch a real report (from India only).
