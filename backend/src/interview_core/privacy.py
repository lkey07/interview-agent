# 'url': links the application builds (README lines at a commit SHA); masking digits would break them.
OPAQUE_FIELDS = {'version', 'bank_version', 'based_on', 'duplicate_of', 'source', 'consent_ref', 'url'}


class Redactor:
    def __init__(self, provider):
        self.provider = provider

    async def structure(self, value):
        if isinstance(value, str):
            return await self.provider.redact_text(value)
        if isinstance(value, list):
            return [await self.structure(v) for v in value]
        if isinstance(value, dict):
            return {
                key: item if key in OPAQUE_FIELDS or key.endswith('_id') else await self.structure(item)
                for key, item in value.items()
            }
        return value
