from __future__ import annotations


STAFF_SYNC_SOURCE_GUILD_ID = 404898041473007616
STAFF_SYNC_TARGET_GUILD_ID = 275515018282532865

# Маппинг ролей: ID роли на сервере администрации (404898041473007616)
# -> ID роли на основном сервере (275515018282532865)
STAFF_ROLE_MAPPING: dict[int, int] = {
    1310322940662775878: 1172562934698868766,  # Организатор мероприятий
    435257064290516992: 882627512750981150,    # Helper
    435256829522477076: 882627871078776852,    # Moder
    435256571845410818: 882627944063856750,    # Admin
    1280141486905888779: 935495335541882910,   # Разбирающий жалобы на форуме
}

MANAGED_SOURCE_ROLE_IDS: frozenset[int] = frozenset(STAFF_ROLE_MAPPING.keys())
MANAGED_TARGET_ROLE_IDS: frozenset[int] = frozenset(STAFF_ROLE_MAPPING.values())


def compute_target_role_diff(
    source_role_ids: set[int] | frozenset[int],
    current_target_role_ids: set[int] | frozenset[int],
) -> tuple[list[int], list[int]]:
    """Compute (role_ids_to_add, role_ids_to_remove) on the target guild."""
    desired_target_ids = {
        target_id
        for source_id, target_id in STAFF_ROLE_MAPPING.items()
        if source_id in source_role_ids
    }
    to_add = [
        target_id
        for target_id in STAFF_ROLE_MAPPING.values()
        if target_id in desired_target_ids and target_id not in current_target_role_ids
    ]
    to_remove = [
        target_id
        for target_id in STAFF_ROLE_MAPPING.values()
        if target_id in current_target_role_ids and target_id not in desired_target_ids
    ]
    return to_add, to_remove
