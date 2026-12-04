"""Canonical text for skill creation and its read-only form preview."""

from .errors import StoreError
from .frontmatter import FrontmatterError, dump_frontmatter, parse_frontmatter
from .names import require_skill_name
from .validator import MAX_COMPATIBILITY, MAX_DESCRIPTION


#: The text fields of a skill a caller may set.  Layers hand them to each other as
#: ``**fields``; ``metadata_extra`` (a mapping) is the one other field the library takes.
SKILL_FIELDS = ("description", "license", "category", "compatibility", "version", "allowed_tools", "body")


def new_skill_fields(name: str, description: str, compatibility: str | None) -> tuple[str, str]:
    name = require_skill_name(name.strip())
    description = (description or "").strip()
    if not description:
        raise StoreError("description is required")
    check_lengths(description, compatibility)
    return name, description


def new_skill_document(
    name: str, description: str, *, license=None, category=None, compatibility=None,
    version=None, allowed_tools=None, metadata_extra=None, body=None, normalize_tools=False,
) -> str:
    data = {"name": name, "description": description}
    for key, value in (("license", license), ("compatibility", compatibility), ("version", version)):
        if value:
            data[key] = value
    if allowed_tools:
        if isinstance(allowed_tools, str):
            allowed_tools = allowed_tools.strip()
        elif normalize_tools and isinstance(allowed_tools, (list, tuple)):
            allowed_tools = [tool.strip() for tool in allowed_tools if str(tool).strip()]
        data["allowed-tools"] = allowed_tools
    metadata = dict(metadata_extra or {})
    if category:
        metadata["category"] = category
    if metadata:
        data["metadata"] = metadata
    if body is None:
        body = f"# {name}\n"
    if not body.endswith("\n"):
        body += "\n"
    return dump_frontmatter(data) + body


def edited_skill_text(
    text: str, name: str, scope_id: str | None = None, *,
    description: str | None = None, license: str | None = None, category: str | None = None,
    compatibility: str | None = None, version: str | None = None, allowed_tools: str | None = None,
    body: str | None = None, metadata_extra: dict | None = None, enforce_limits: bool = False,
) -> tuple[str, bool]:
    """Apply editor fields to a document, keeping unrelated frontmatter and key order.

    Returns ``(content, changed)``.  The global Store passes ``enforce_limits``
    (description/compatibility length) and ``metadata_extra``; agent scopes do
    not.  ``scope_id`` only words the error messages.
    """
    where = f" in scope '{scope_id}'" if scope_id else ""
    try:
        data, original_body = parse_frontmatter(text)
    except FrontmatterError as exc:
        # An unparseable document treated as "no frontmatter" would be re-emitted
        # as the *body* under a fresh block: four '---' fences, no 'name'.
        raise StoreError(
            f"cannot safely edit skill '{name}'{where}: its frontmatter is "
            f"malformed ({exc}); repair it by hand first"
        ) from exc
    original_keys = list(data.keys())
    if description is not None:
        description = description.strip()
        if not description:
            raise StoreError("description cannot be empty")
    if enforce_limits:
        check_lengths(description, compatibility)
    updates = {
        "description": description,
        "license": license,
        "compatibility": compatibility,
        "version": version,
        "allowed-tools": allowed_tools.strip() if allowed_tools is not None else None,
    }
    changed = _apply_values(data, {key: value for key, value in updates.items() if value is not None})
    changed |= _apply_metadata(data, category, metadata_extra)
    if body is not None:
        if not body.endswith("\n"):
            body += "\n"
        changed |= body != original_body
        original_body = body
    if not changed:
        return text, False
    order = original_keys + [key for key in data if key not in original_keys]
    return dump_frontmatter(data, key_order=order) + original_body, True


def check_lengths(description: str | None, compatibility: str | None) -> None:
    """Refuse a description or compatibility over the specification's length.

    Creating a skill enforces this in every scope; the editors enforce it only for the
    global library, so an agent folder's existing longer text can still be edited.
    """
    for field, value, limit in (
        ("description", description, MAX_DESCRIPTION),
        ("compatibility", compatibility, MAX_COMPATIBILITY),
    ):
        if value is not None and len(value) > limit:
            raise StoreError(f"{field} exceeds {limit} characters")


def _apply_values(data: dict, updates: dict) -> bool:
    changes = {key: value for key, value in updates.items() if data.get(key) != value}
    data.update(changes)
    return bool(changes)


def _apply_metadata(data: dict, category: str | None, extra: dict | None) -> bool:
    if category is None and not extra:
        return False
    if not isinstance(data.get("metadata"), dict):
        data["metadata"] = {}
    metadata = data["metadata"]
    category_changed = category is not None and _apply_values(metadata, {"category": category})
    return _apply_values(metadata, extra or {}) or category_changed
