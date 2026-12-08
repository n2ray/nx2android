// Android 3D World 1.2.2. Copied before the loader seals the code pages.
// Only repeat movement while the original scene and its live actor kit still exist.
extern _Atomic int dm_mario_ticks;
extern const unsigned char dm_mario_stub[], dm_mario_tick_pointer[], dm_mario_stub_end[];
__asm__(
    ".pushsection .rodata\n"
    ".balign 8\n"
    "dm_mario_stub:\n"
    "    ldr x9, dm_mario_tick_pointer\n"
    "    ldar w9, [x9]\n"
    "    cmp w9, #1\n"
    "    b.eq original_movement\n"
    "    stp x19, x20, [sp, #-48]!\n"
    "    str x22, [sp, #32]\n"
    "    sub w22, w9, #1\n"
    "    stp x21, x30, [sp, #16]\n"
    "    mov x19, x0\n"
    "    bl active_kit\n"
    "    mov x20, x0\n"
    "    mov x0, x19\n"
    "    bl original_movement\n"
    "    mov x21, x0\n"
    "again:\n"
    "    cbz x20, done\n"
    "    mov x0, x19\n"
    "    bl active_kit\n"
    "    cmp x0, x20\n"
    "    b.ne done\n"
    "    bl . + (0x831fa0 - 0x9c4a90 - (. - dm_mario_stub))\n"
    "    mov x0, x19\n"
    "    bl original_movement\n"
    "    mov x21, x0\n"
    "    subs w22, w22, #1\n"
    "    b.ne again\n"
    "done:\n"
    "    mov x0, x21\n"
    "    ldp x21, x30, [sp, #16]\n"
    "    ldr x22, [sp, #32]\n"
    "    ldp x19, x20, [sp], #48\n"
    "    ret\n"
    "active_kit:\n"
    "    ldr x0, [x0, #0x10]\n"
    "    cbz x0, inactive\n"
    "    ldr x0, [x0, #0x78]\n"
    "    cbz x0, inactive\n"
    "    ldrb w9, [x0, #0x80]\n"
    "    cbz w9, inactive\n"
    "    ldr x0, [x0, #0x90]\n"
    "    ret\n"
    "inactive:\n"
    "    mov x0, xzr\n"
    "    ret\n"
    "original_movement:\n"
    "    str x19, [sp, #-32]!\n"
    "    b . + (0x418934 - 0x9c4a90 - (. - dm_mario_stub))\n"
    ".balign 8\n"
    "dm_mario_tick_pointer:\n"
    ".quad 0\n"
    "dm_mario_stub_end:\n"
    ".popsection\n");
static void mario_player_rate_install(module_t *m) {
    if (strcmp(m->name, "main") || strcmp(m->build_id, "635fe25c7cb69847f41b49f19cd9aa89")) return;
    const unsigned entry = 0x418930, cave = 0x9c4a90;
    uint32_t branch = 0x14000000u | ((cave - entry) >> 2);
    size_t size = (uintptr_t)dm_mario_stub_end - (uintptr_t)dm_mario_stub;
    uint32_t *ins = (uint32_t *)(m->base + entry);
    if (m->text_end != cave || cave + size > m->ro_off || m->ro_off > m->size)
        die("Mario 1.2.2 movement layout mismatch");
    size_t used = 0;
    if (*ins == branch) {
        // Migrate the previously deployed fixed-30 experiment in memory.
        uint64_t hash = 14695981039346656037ull;
        used = 132;
        for (size_t i = 0; i < used; i++) hash = (hash ^ m->base[cave + i]) * 1099511628211ull;
        if (hash != 0x9c3728989fa1b3d9ull) die("unexpected Mario 30 fps stub");
    } else if (*ins != 0xf81e0ff3) die("unexpected Mario movement entry");
    for (size_t i = used; i < size; i++) if (m->base[cave + i]) die("Mario movement padding in use");
    memcpy(m->base + cave, dm_mario_stub, size);
    uintptr_t ticks = (uintptr_t)&dm_mario_ticks;
    memcpy(m->base + cave + ((uintptr_t)dm_mario_tick_pointer - (uintptr_t)dm_mario_stub), &ticks, sizeof ticks);
    *ins = branch;
    __builtin___clear_cache((char *)ins, (char *)(ins + 1));
    __builtin___clear_cache((char *)m->base + cave, (char *)m->base + cave + size);
    LOG("Mario 1.2.2 player-selectable movement rate installed");
}
