# Security Policy

## Supported versions

Only the latest released version receives security fixes. Version 0.1.0 is an alpha
release and its HTTP server is explicitly development-only.

## Reporting

Please report suspected vulnerabilities privately to the repository maintainers via
the hosting platform's private security-reporting feature. Include a minimal
reproduction and impact assessment; do not publish credentials or private evaluation
data. If private reporting is unavailable, open a non-sensitive request for a maintainer
contact rather than posting exploit details.

## Data and local service safety

- Do not commit real API keys, customer questions, confidential documents, or traces.
- The bundled HTTP evaluation server has no authentication or TLS; bind it to
  `127.0.0.1` only.
- Treat questions, retrieved text, answers, and judge output as untrusted content.
  The built-in HTML report escapes them; custom reporters should do the same.
- HTTP adapter headers may contain secrets. Use environment-managed credentials and
  avoid recording them in trace metadata or source-controlled configs.
