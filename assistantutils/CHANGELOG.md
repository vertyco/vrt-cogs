# AssistantUtils Changelog

## v1.11.0

- **Changed**: `fetch_url` works with public http and https addresses, up to 5 redirects, 2 MB and 30 seconds. Methods other than GET are for moderators.
- **Changed**: thread handling in `fetch_channel_history`, `search_messages` and `get_pinned_messages`.

## v1.10.0

- **New**: `fetch_channel_history` can now surface image attachments (screenshots) to vision models and inline the contents of attached text files (json, txt, csv, yaml, log, etc.). Added `include_images` and `include_text_attachments` params (both default true), so the model can opt out when it only needs text.
