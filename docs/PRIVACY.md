# Privacy and Birth Data

Birth date/time/place, gender, life events and session transcripts are sensitive
personal data. This scaffold is **local-first** and does not call the network or send
telemetry.

## Local-first defaults

- Sessions are stored under the local gitignored `var/sessions/` directory.
- Do not commit real birth data, personal events or session logs.
- Review/delete local sessions before sharing a machine or repository.
- Keep backups/access controls on any local store containing real data.

## Before any hosted/public deployment

A hosted service is **not** part of this scaffold and must not be deployed without a
separate privacy/security review covering:

- explicit consent and lawful basis;
- data minimisation, retention and deletion;
- encryption in transit and at rest;
- access controls, logging/redaction and incident response;
- third-party processor/region terms;
- user export and account deletion;
- age/vulnerable-user safeguards and abuse handling.

## Sharing checklist

Before sharing a report/session, remove names, exact birth data, locations, health,
relationship, financial or other identifying life facts unless the person consented.
