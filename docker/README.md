# Ecosystem Docker Services (Opt-In Profiles)

These optional external services implement Cycle 2 of [`docs/ECOSYSTEM_INTEGRATION_SPEC.md`](../docs/ECOSYSTEM_INTEGRATION_SPEC.md) without embedding GPLv3/AGPL-3.0 code inside the Karkas Desk portal:

- **Profile `paperless`**: `Paperless-ngx` OCR archive bound to `127.0.0.1:18010`, watching `00_MASTER_CONTEXT/equipment_datasheets/` read-only. Connect by setting `PAPERLESS_URL=http://127.0.0.1:18010` and `PAPERLESS_TOKEN=<token>` in `.env`.
- **Profile `field-voice`**: `Faster-Whisper` CPU (`127.0.0.1:18000`) + `n8n` (`127.0.0.1:15678`) to transcribe Telegram/WhatsApp field voice notes and POST structured RFCs to `http://host.docker.internal:8090/api/webhooks/field-voice-rfc`.
- **Cycle 3 (`DocuSeal`)**: Intentionally commented out until Cycle 3 Sign-Off / Change Orders rollout.

All services include explicit `mem_limit` caps and stay **stopped by default** so host RAM/Swap (shared with `Ollama`, `LiteLLM`, `Langfuse`, and `FreeCAD`/`Blender`) is never starved.
