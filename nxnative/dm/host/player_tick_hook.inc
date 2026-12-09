// Install the selected build's movement hook before the module is sealed.
extern _Atomic int dm_player_ticks;
static void player_tick_hook_install(module_t *m) {
    if (strcmp(m->name, "main") || strcmp(m->build_id, DM_TICK_BUILD)) return;
    static const unsigned char code[] = { DM_TICK_CODE };
    const unsigned entry = DM_TICK_ENTRY, cave = DM_TICK_CAVE;
    uint32_t branch = 0x14000000u | ((cave - entry) >> 2);
    size_t size = sizeof code;
    if (m->text_end != cave || m->ro_off > m->size || m->ro_off < cave || size > m->ro_off - cave)
        die("player tick hook layout mismatch");
    uint32_t *ins = (uint32_t *)(m->base + entry);

    size_t used = 0;
    if (*ins == branch) {
        // Migrate the previously deployed fixed-30 experiment in memory.
        uint64_t hash = 14695981039346656037ull;
        used = DM_TICK_LEGACY_LEN;
        for (size_t i = 0; i < used; i++) hash = (hash ^ m->base[cave + i]) * 1099511628211ull;
        if (hash != DM_TICK_LEGACY_HASH) die("unexpected legacy tick stub");
    } else if (*ins != DM_TICK_ORIGINAL) die("unexpected tick hook entry");
    for (size_t i = used; i < size; i++) if (m->base[cave + i]) die("tick hook padding in use");
    memcpy(m->base + cave, code, size);
    uintptr_t ticks = (uintptr_t)&dm_player_ticks;
    memcpy(m->base + cave + DM_TICK_POINTER, &ticks, sizeof ticks);
    *ins = branch;
    __builtin___clear_cache((char *)ins, (char *)(ins + 1));
    __builtin___clear_cache((char *)m->base + cave, (char *)m->base + cave + size);
    LOG("player tick hook installed for %s", m->build_id);
}
