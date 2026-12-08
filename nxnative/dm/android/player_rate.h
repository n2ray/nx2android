#pragma once
#include "game_profile.h"

#define DM_MARIO_RATE (DM_GAME_PROGRAM_ID == 0x010028600EBDA000ull)
#define DM_OCTOPATH_RATE (DM_GAME_PROGRAM_ID == 0x010057D006492000ull)
#define DM_PLAYER_RATE (DM_MARIO_RATE || DM_OCTOPATH_RATE)

int dm_player_display_rate(void);
int dm_player_render_rate(void);
