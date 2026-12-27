"""Determine the future all-mail search scope from selectable LIST entries."""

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
    for flags, _, name in entries:
        attrs = {flag.lower() for flag in flags}
        if attrs & {b"\\noselect", b"\\nonexistent"}:
            continue
        roles = [role for flag, role in ROLES.items() if flag in attrs]
        role = roles[0] if len(roles) == 1 else None
        if len(roles) > 1 or (name.upper() == "INBOX" and role in ("junk", "trash")):
            conflict = True
        folders.append(Folder(name=name, role=role, included_by_default=None))

    if exclusions:
        chosen = {exclusions.junk, exclusions.trash}
        if not chosen.issubset({folder.name for folder in folders}):
            return FolderScope(folders=folders, scope_status="confirmation_required")
        for folder in folders:
            folder.included_by_default = folder.name not in chosen
        return FolderScope(folders=folders, scope_status="user")

    roles = [folder.role for folder in folders]
    if conflict or roles.count("junk") != 1 or roles.count("trash") != 1:
        return FolderScope(folders=folders, scope_status="confirmation_required")
    for folder in folders:
        folder.included_by_default = folder.role not in ("junk", "trash")
    return FolderScope(folders=folders, scope_status="server")
