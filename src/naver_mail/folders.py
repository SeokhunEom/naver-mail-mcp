"""Determine the future all-mail search scope from selectable LIST entries."""

from pydantic import ValidationError

from .contracts import Folder, FolderRole, FolderScope
from .settings import Exclusions

ROLES: dict[bytes, FolderRole] = {
    b"\\junk": "junk",
    b"\\trash": "trash",
    b"\\sent": "sent",
    b"\\archive": "archive",
}


def folder_scope(entries, exclusions: Exclusions | None) -> FolderScope:
    folders = []
    conflict = False
    unsupported = 0
    for flags, _, name in entries:
        attrs = {flag.lower() for flag in flags}
        if attrs & {b"\\noselect", b"\\nonexistent"}:
            continue
        roles = [role for flag, role in ROLES.items() if flag in attrs]
        role = roles[0] if len(roles) == 1 else None
        if len(roles) > 1 or (name.upper() == "INBOX" and role in ("junk", "trash")):
            conflict = True
        try:
            folders.append(Folder(name=name, role=role, included_by_default=None))
        except ValidationError:
            unsupported += 1

    scope = FolderScope(
        folders=folders, scope_status="confirmation_required", unsupported_count=unsupported
    )
    if exclusions:
        chosen = {exclusions.junk, exclusions.trash}
        if not chosen.issubset({folder.name for folder in folders}):
            return scope
        scope.scope_status = "user"
    else:
        roles = [folder.role for folder in folders]
        if conflict or roles.count("junk") != 1 or roles.count("trash") != 1:
            return scope
        chosen = {folder.name for folder in folders if folder.role in ("junk", "trash")}
        if len(chosen) != 2:
            return scope
        scope.scope_status = "server"
    for folder in folders:
        folder.included_by_default = folder.name not in chosen
    return scope
