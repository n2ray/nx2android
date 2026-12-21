#pragma once
#include "android_profile.h"

#ifdef DM_PLAYER_RATE_ROWS
#define DM_PLAYER_RATE 1
#endif

int dm_player_rate_choice(void);
int dm_player_display_rate(void);
int dm_player_render_rate(void);
void dm_player_rate_select_build(const char *build);
