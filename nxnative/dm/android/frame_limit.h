#pragma once
static inline int dm_frame_limit_valid(int v) { return v == 0 || v == 30 || v == 60; }
static inline int dm_frame_limit_index(int v) { return v == 30 ? 1 : v == 60 ? 2 : 0; }
static inline int dm_frame_limit_step(int current, int alternate, int direction, int wrap) {
    if (wrap) return current ? 0 : alternate;
    return direction < 0 ? 0 : alternate;
}
