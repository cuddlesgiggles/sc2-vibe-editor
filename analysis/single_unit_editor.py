# -*- coding: utf-8 -*-
"""单一兵种作战（single_unit）脚本生成器。

2v2 团队骨架：玩家 + 1 个 AI 队友 vs 2 个 AI 敌人；每人一个兵种、本局不能换，
自动产兵、升级生命。地图中线有 3 座可占领哨站（团队占塔、产矿/瓦斯），
每队 2 座防御塔保护核心，拆完防御塔才能打核心。团队经济是晶体矿 + 瓦斯，
击杀/占塔记胜利点；45 分钟后按 10000 胜利点判胜（可配置）。
"""
from __future__ import annotations

import json


SINGLE_UNITS = [
    ("Marine", "机枪"),
    ("Zergling", "小狗"),
    ("Zealot", "叉子"),
    ("Roach", "蟑螂"),
    ("Stalker", "追猎"),
    ("Hydralisk", "刺蛇"),
]


SINGLE_TEMPLATE = r'''include "TriggerLibs/NativeLib"

const int SU_PLAYER = 1;
const int SU_ALLY = 2;
const int SU_ENEMY1 = 3;
const int SU_ENEMY2 = 4;
const int SU_ALLY2 = 5;
const int SU_ALLY3 = 6;
const int SU_ALLY4 = 7;
const int SU_ENEMY3 = 8;
const int SU_ENEMY4 = 9;
const int SU_ENEMY5 = 10;
const int SU_TEAM_A = 1;
const int SU_TEAM_B = 2;
const int SU_CHOICES = 6;
const int SU_TOWERS = 6;
const int SU_TEAM_TOWERS = 4;
const int SU_START_MINERALS = @@START_MINERALS@@;
const int SU_SPAWN_SECONDS = @@SPAWN_SECONDS@@;
const int SU_ENEMY_SPAWN_SECONDS = @@ENEMY_SPAWN_SECONDS@@;
const int SU_ALLY_SPAWN_SECONDS = @@ALLY_SPAWN_SECONDS@@;
const int SU_BOSS_SECONDS = @@BOSS_SECONDS@@;
const int SU_BOSS_HP = @@BOSS_HP@@;
const int SU_ARTIFACT_COST = @@ARTIFACT_COST@@;
const int SU_ARTIFACT_MAX = 100;
const int SU_SURRENDER_AFTER = @@SURRENDER_AFTER@@;
const int SU_UPGRADE_COST = @@UPGRADE_COST@@;
const int SU_INCOME_COST = @@INCOME_COST@@;
const int SU_DEFAULT_CHOICE = @@DEFAULT_CHOICE@@;
const int SU_DEFAULT_MODE = @@DEFAULT_MODE@@;
const int SU_MODE_STANDARD = 1;
const int SU_MODE_BLITZ = 2;
const int SU_MODE_ECONOMY = 3;
const int SU_MODE_SIEGE = 4;
const int SU_MODE_BOSS = 5;
const int SU_MODES = 5;
const int SU_MAX_SECONDS = @@MAX_SECONDS@@;
const int SU_CORE_HP = @@CORE_HP@@;
const int SU_ENEMY_CORE_HP = @@ENEMY_CORE_HP@@;
const int SU_WIN_SECONDS = @@WIN_SECONDS@@;
const int SU_WIN_POINTS = @@WIN_POINTS@@;

string[SU_CHOICES] gv_choices;
string gv_unit;
int gv_choice = 0;
int gv_chosen = 0;
int gv_mode = SU_MODE_STANDARD;
int gv_modePicked = 0;
int gv_bans = 0;
int[SU_CHOICES] gv_banned;
int gv_spawns = 0;
int gv_allySpawns = 0;
int gv_enemySpawns = 0;
int gv_kills = 0;
int gv_minerals = SU_START_MINERALS;
int gv_gas = 0;
int gv_gasIncome = 0;
int gv_gasEarned = 0;
int gv_winPoints = 0;
int gv_upgrades = 0;
int gv_incomeLevel = 1;
int gv_captures = 0;
int gv_tick = 0;
int gv_status = 0;
int gv_surrendered = 0;
int gv_playerCoreHp = SU_CORE_HP;
int gv_enemyCoreHp = SU_ENEMY_CORE_HP;
int gv_teamATowersAlive = SU_TEAM_TOWERS;
int gv_teamBTowersAlive = SU_TEAM_TOWERS;
int gv_teamATowersLost = 0;
int gv_teamBTowersLost = 0;
int gv_teamATowerHp = 800;
int gv_teamBTowerHp = 800;
int gv_teamACoreOpen = 0;
int gv_teamBCoreOpen = 0;
int[5] gv_teamAOwners;
int[5] gv_teamBOwners;
unit gv_playerCore;
unit gv_enemyCore;
unit gv_boss;
unit gv_boss2;
int gv_bossWave = 0;
int gv_bossReward = 10;
unit[SU_TEAM_TOWERS] gv_teamATowerUnits;
unit[SU_TEAM_TOWERS] gv_teamBTowerUnits;
unitgroup gv_playerUnits;
unitgroup gv_enemyUnits;
unitgroup gv_bossUnits;
unitgroup gv_towerUnits;
int gv_bossesSpawned = 0;
int gv_bossKills = 0;
int gv_bossHp = 0;
int gv_bossSpawnX = 64;
int gv_bossSpawnY = 64;
int gv_artifactEnergy = SU_ARTIFACT_COST;
int gv_artifactCasts = 0;
int gv_artifactHeals = 0;
int gv_artifactBoosts = 0;
int gv_artifactBolts = 0;
int gv_artifactLast = 0;
int gv_unitBaseLife = 0;
int gv_textTags = 0;
fixed[SU_TOWERS] gv_towerX;
fixed[SU_TOWERS] gv_towerY;
int[SU_TOWERS] gv_towerOwner;
int[SU_TOWERS] gv_towerProgress;
int gv_dlg;
int gv_modeDlg;
int[SU_CHOICES] gv_btnPick;
int[SU_MODES] gv_btnMode;
int gv_btnUpgrade;
int gv_btnTech;
int gv_btnSurrender;
int gv_surrenderDlg;
int gv_btnSurrenderYes;
int gv_btnSurrenderNo;
int[3] gv_btnArtifact;
int gv_board;
int gv_rankBoard;
int[10] gv_lbOrder;
int[11] gv_killsByOwner;
int gv_leaderboardRows = 0;
int gv_leaderboardTop = 0;
trigger gt_tick;
trigger gt_death;

void suInitChoices()
{
    gv_choices[0] = "Marine";
    gv_choices[1] = "Zergling";
    gv_choices[2] = "Zealot";
    gv_choices[3] = "Roach";
    gv_choices[4] = "Stalker";
    gv_choices[5] = "Hydralisk";
}

int suTeamOf(int owner)
{
    if (owner == SU_PLAYER || owner == SU_ALLY || owner == SU_ALLY2
        || owner == SU_ALLY3 || owner == SU_ALLY4) {
        return SU_TEAM_A;
    }
    if (owner == SU_ENEMY1 || owner == SU_ENEMY2 || owner == SU_ENEMY3
        || owner == SU_ENEMY4 || owner == SU_ENEMY5) {
        return SU_TEAM_B;
    }
    return 0;
}

int suTeamATowersAliveCount()
{
    int i;
    int n;
    n = 0;
    for (i = 0; i < SU_TEAM_TOWERS; i += 1) {
        if (gv_teamATowerUnits[i] != null && UnitIsAlive(gv_teamATowerUnits[i])) {
            n += 1;
        }
    }
    return n;
}

int suTeamBTowersAliveCount()
{
    int i;
    int n;
    n = 0;
    for (i = 0; i < SU_TEAM_TOWERS; i += 1) {
        if (gv_teamBTowerUnits[i] != null && UnitIsAlive(gv_teamBTowerUnits[i])) {
            n += 1;
        }
    }
    return n;
}

unit suNearestEnemyTower(unit u)
{
    int i;
    unit t;
    unit best;
    fixed dx;
    fixed dy;
    fixed d2;
    fixed bestd;
    int team;
    best = null;
    bestd = 1000000.0;
    team = suTeamOf(UnitGetOwner(u));
    for (i = 0; i < SU_TEAM_TOWERS; i += 1) {
        if (team == SU_TEAM_A) {
            t = gv_teamBTowerUnits[i];
        }
        else {
            t = gv_teamATowerUnits[i];
        }
        if (t == null || !UnitIsAlive(t)) {
            continue;
        }
        dx = PointGetX(UnitGetPosition(u)) - PointGetX(UnitGetPosition(t));
        dy = PointGetY(UnitGetPosition(u)) - PointGetY(UnitGetPosition(t));
        d2 = dx * dx + dy * dy;
        if (d2 < bestd) {
            best = t;
            bestd = d2;
        }
    }
    return best;
}

unit suEnemyCore(unit u)
{
    if (suTeamOf(UnitGetOwner(u)) == SU_TEAM_A) {
        return gv_enemyCore;
    }
    return gv_playerCore;
}

int suTowerCount(int team)
{
    int i;
    int n;
    n = 0;
    for (i = 0; i < SU_TOWERS; i += 1) {
        if (gv_towerOwner[i] == team) {
            n += 1;
        }
    }
    return n;
}

int suTeamUnitsNear(int team, fixed tx, fixed ty, fixed r2)
{
    int i;
    int n;
    int c;
    unit u;
    fixed dx;
    fixed dy;
    fixed d2;
    c = 0;
    n = UnitGroupCount(gv_playerUnits, c_unitCountAll);
    for (i = 1; i <= n; i += 1) {
        u = UnitGroupUnit(gv_playerUnits, i);
        if (u == null || !UnitIsAlive(u) || suTeamOf(UnitGetOwner(u)) != team) {
            continue;
        }
        dx = PointGetX(UnitGetPosition(u)) - tx;
        dy = PointGetY(UnitGetPosition(u)) - ty;
        d2 = dx * dx + dy * dy;
        if (d2 <= r2) {
            c += 1;
        }
    }
    n = UnitGroupCount(gv_enemyUnits, c_unitCountAll);
    for (i = 1; i <= n; i += 1) {
        u = UnitGroupUnit(gv_enemyUnits, i);
        if (u == null || !UnitIsAlive(u) || suTeamOf(UnitGetOwner(u)) != team) {
            continue;
        }
        dx = PointGetX(UnitGetPosition(u)) - tx;
        dy = PointGetY(UnitGetPosition(u)) - ty;
        d2 = dx * dx + dy * dy;
        if (d2 <= r2) {
            c += 1;
        }
    }
    return c;
}

void suDamageTowers()
{
    int a;
    int b;
    int i;
    a = suTeamUnitsNear(SU_TEAM_B, 26.0, 64.0, 324.0);
    b = suTeamUnitsNear(SU_TEAM_A, 102.0, 64.0, 324.0);
    if (a > 0 && gv_teamATowerHp > 0) {
        gv_teamATowerHp -= a * 5;
        if (gv_teamATowerHp <= 0) {
            gv_teamATowerHp = 0;
            gv_teamATowersAlive = 0;
            gv_teamATowersLost = SU_TEAM_TOWERS;
            for (i = 0; i < SU_TEAM_TOWERS; i += 1) {
                if (gv_teamATowerUnits[i] != null) {
                    UnitRemove(gv_teamATowerUnits[i]);
                    gv_teamATowerUnits[i] = null;
                }
            }
        }
    }
    if (b > 0 && gv_teamBTowerHp > 0) {
        gv_teamBTowerHp -= b * 5;
        if (gv_teamBTowerHp <= 0) {
            gv_teamBTowerHp = 0;
            gv_teamBTowersAlive = 0;
            gv_teamBTowersLost = SU_TEAM_TOWERS;
            for (i = 0; i < SU_TEAM_TOWERS; i += 1) {
                if (gv_teamBTowerUnits[i] != null) {
                    UnitRemove(gv_teamBTowerUnits[i]);
                    gv_teamBTowerUnits[i] = null;
                }
            }
        }
    }
}

void suShieldCores()
{
    if (gv_teamATowersAlive > 0) {
        if (gv_playerCore != null) {
            UnitSetPropertyFixed(gv_playerCore, c_unitPropLifeMax, IntToFixed(100000));
            UnitSetPropertyFixed(gv_playerCore, c_unitPropLife, IntToFixed(100000));
        }
        gv_playerCoreHp = SU_CORE_HP;
    }
    else if (gv_teamACoreOpen == 0) {
        gv_teamACoreOpen = 1;
        if (gv_playerCore != null) {
            UnitSetPropertyFixed(gv_playerCore, c_unitPropLifeMax, IntToFixed(SU_CORE_HP));
            UnitSetPropertyFixed(gv_playerCore, c_unitPropLife, IntToFixed(SU_CORE_HP));
        }
        gv_playerCoreHp = SU_CORE_HP;
    }
    if (gv_teamBTowersAlive > 0) {
        if (gv_enemyCore != null) {
            UnitSetPropertyFixed(gv_enemyCore, c_unitPropLifeMax, IntToFixed(100000));
            UnitSetPropertyFixed(gv_enemyCore, c_unitPropLife, IntToFixed(100000));
        }
        gv_enemyCoreHp = SU_ENEMY_CORE_HP;
    }
    else if (gv_teamBCoreOpen == 0) {
        gv_teamBCoreOpen = 1;
        if (gv_enemyCore != null) {
            UnitSetPropertyFixed(gv_enemyCore, c_unitPropLifeMax, IntToFixed(SU_ENEMY_CORE_HP));
            UnitSetPropertyFixed(gv_enemyCore, c_unitPropLife, IntToFixed(SU_ENEMY_CORE_HP));
        }
        gv_enemyCoreHp = SU_ENEMY_CORE_HP;
    }
}

int suTowerIncome()
{
    return suTowerCount(SU_TEAM_A) * (1 + gv_incomeLevel);
}

int suGasIncome()
{
    return 5 + suTowerCount(SU_TEAM_A) * 3;
}

string suModeName()
{
    if (gv_mode == SU_MODE_BLITZ) {
        return "Blitz";
    }
    if (gv_mode == SU_MODE_ECONOMY) {
        return "Economy";
    }
    if (gv_mode == SU_MODE_SIEGE) {
        return "Siege";
    }
    if (gv_mode == SU_MODE_BOSS) {
        return "Boss Rush";
    }
    return "Standard";
}

int suPlayerSpawnInterval()
{
    int v;
    if (gv_mode == SU_MODE_BLITZ) {
        v = SU_SPAWN_SECONDS / 2;
        if (v < 2) {
            v = 2;
        }
        return v;
    }
    return SU_SPAWN_SECONDS;
}

int suAllySpawnInterval()
{
    int v;
    if (gv_mode == SU_MODE_BLITZ) {
        v = SU_ALLY_SPAWN_SECONDS / 2;
        if (v < 2) {
            v = 2;
        }
        return v;
    }
    return SU_ALLY_SPAWN_SECONDS;
}

int suEnemySpawnInterval()
{
    int v;
    if (gv_mode == SU_MODE_BLITZ) {
        v = SU_ENEMY_SPAWN_SECONDS / 2;
        if (v < 2) {
            v = 2;
        }
        return v;
    }
    return SU_ENEMY_SPAWN_SECONDS;
}

int suBossInterval()
{
    if (gv_mode == SU_MODE_BOSS) {
        return 30;
    }
    return SU_BOSS_SECONDS;
}

int suTowerNear(unitgroup ug, int idx)
{
    int i;
    int n;
    int c;
    unit u;
    fixed dx;
    fixed dy;
    fixed d2;
    c = 0;
    n = UnitGroupCount(ug, c_unitCountAll);
    for (i = 1; i <= n; i += 1) {
        u = UnitGroupUnit(ug, i);
        if (u == null || !UnitIsAlive(u)) {
            continue;
        }
        dx = PointGetX(UnitGetPosition(u)) - gv_towerX[idx];
        dy = PointGetY(UnitGetPosition(u)) - gv_towerY[idx];
        d2 = dx * dx + dy * dy;
        if (d2 <= 100.0) {
            c += 1;
        }
    }
    return c;
}

void suUpdateTowers()
{
    int i;
    int pn;
    int en;
    unit u;
    for (i = 0; i < SU_TOWERS; i += 1) {
        pn = suTowerNear(gv_playerUnits, i);
        en = suTowerNear(gv_enemyUnits, i);
        if (pn > 0 && en == 0) {
            if (gv_towerOwner[i] != SU_TEAM_A) {
                gv_towerProgress[i] += 10;
                if (gv_towerProgress[i] >= 100) {
                    gv_towerProgress[i] = 0;
                    gv_towerOwner[i] = SU_TEAM_A;
                    gv_captures += 1;
                    gv_winPoints += 10;
                    u = UnitGroupUnit(gv_towerUnits, i + 1);
                    if (u != null) {
                        UnitSetOwner(u, SU_PLAYER, true);
                    }
                }
            }
        }
        else if (en > 0 && pn == 0) {
            if (gv_towerOwner[i] != SU_TEAM_B) {
                gv_towerProgress[i] -= 10;
                if (gv_towerProgress[i] <= -100) {
                    gv_towerProgress[i] = 0;
                    gv_towerOwner[i] = SU_TEAM_B;
                    u = UnitGroupUnit(gv_towerUnits, i + 1);
                    if (u != null) {
                        UnitSetOwner(u, SU_ENEMY1, true);
                    }
                }
            }
        }
    }
}

void suUpdateHud()
{
    BoardItemSetText(gv_board, 1, 1, StringToText("Unit"));
    if (gv_chosen == 0) {
        BoardItemSetText(gv_board, 2, 1, StringToText("Mode: ") + StringToText(suModeName()));
    }
    else {
        BoardItemSetText(gv_board, 2, 1, StringToText(gv_unit) + StringToText(" (5v5)"));
    }
    BoardItemSetText(gv_board, 1, 2, StringToText("Team A Artifact"));
    BoardItemSetText(gv_board, 2, 2, IntToText(gv_playerCoreHp));
    BoardItemSetText(gv_board, 1, 3, StringToText("Team B Artifact"));
    BoardItemSetText(gv_board, 2, 3, IntToText(gv_enemyCoreHp));
    BoardItemSetText(gv_board, 1, 4, StringToText("Minerals"));
    BoardItemSetText(gv_board, 2, 4, IntToText(gv_minerals));
    BoardItemSetText(gv_board, 1, 5, StringToText("Gas"));
    BoardItemSetText(gv_board, 2, 5, IntToText(gv_gas));
    BoardItemSetText(gv_board, 1, 6, StringToText("Win Pts"));
    BoardItemSetText(gv_board, 2, 6, IntToText(gv_winPoints));
    BoardItemSetText(gv_board, 1, 7, StringToText("Upgrades"));
    BoardItemSetText(gv_board, 2, 7, IntToText(gv_upgrades));
    BoardItemSetText(gv_board, 1, 8, StringToText("Spawns P/A/E"));
    BoardItemSetText(gv_board, 2, 8, IntToText(gv_spawns)
                     + StringToText("/") + IntToText(gv_allySpawns)
                     + StringToText("/") + IntToText(gv_enemySpawns));
    BoardItemSetText(gv_board, 1, 9, StringToText("Kills"));
    BoardItemSetText(gv_board, 2, 9, IntToText(gv_kills));
    BoardItemSetText(gv_board, 1, 10, StringToText("Time"));
    BoardItemSetText(gv_board, 2, 10, IntToText(gv_tick));
    BoardItemSetText(gv_board, 1, 11, StringToText("Def Towers"));
    BoardItemSetText(gv_board, 2, 11, StringToText("A") + IntToText(suTeamATowersAliveCount())
                     + StringToText(" B") + IntToText(suTeamBTowersAliveCount()));
    BoardItemSetText(gv_board, 1, 12, StringToText("Sites"));
    BoardItemSetText(gv_board, 2, 12, StringToText("A") + IntToText(suTowerCount(SU_TEAM_A))
                     + StringToText(" B") + IntToText(suTowerCount(SU_TEAM_B)));
    BoardItemSetText(gv_board, 1, 13, StringToText("Income"));
    BoardItemSetText(gv_board, 2, 13, StringToText("+") + IntToText(suTowerIncome())
                     + StringToText("/s"));
    BoardItemSetText(gv_board, 1, 14, StringToText("Tech"));
    BoardItemSetText(gv_board, 2, 14, StringToText("Lv") + IntToText(gv_incomeLevel));
    BoardItemSetText(gv_board, 1, 15, StringToText("Gas/s"));
    BoardItemSetText(gv_board, 2, 15, StringToText("+") + IntToText(gv_gasIncome));
    BoardItemSetText(gv_board, 1, 16, StringToText("Boss"));
    if (gv_boss != null && UnitIsAlive(gv_boss)) {
        BoardItemSetText(gv_board, 2, 16,
                         StringToText("W") + IntToText(gv_bossWave)
                         + StringToText(" HP ") + IntToText(gv_bossHp));
    }
    else if (gv_boss2 != null && UnitIsAlive(gv_boss2)) {
        BoardItemSetText(gv_board, 2, 16,
                         StringToText("W") + IntToText(gv_bossWave)
                         + StringToText(" HP ") + IntToText(gv_bossHp));
    }
    else {
        BoardItemSetText(gv_board, 2, 16,
                         StringToText("W") + IntToText(gv_bossWave)
                         + StringToText(" next ")
                         + IntToText(suBossInterval() - (gv_tick % suBossInterval()))
                         + StringToText("s / kills ") + IntToText(gv_bossKills));
    }
    BoardItemSetText(gv_board, 1, 17, StringToText("Artifact"));
    BoardItemSetText(gv_board, 2, 17,
                     StringToText("E") + IntToText(gv_artifactEnergy)
                     + StringToText(" C") + IntToText(gv_artifactCasts));
}

void suSortLeaderboard()
{
    int i;
    int j;
    int tmp;
    for (i = 0; i < 10; i += 1) {
        gv_lbOrder[i] = i + 1;
    }
    for (i = 0; i < 9; i += 1) {
        for (j = i + 1; j < 10; j += 1) {
            if (gv_killsByOwner[gv_lbOrder[j]] > gv_killsByOwner[gv_lbOrder[i]]) {
                tmp = gv_lbOrder[i];
                gv_lbOrder[i] = gv_lbOrder[j];
                gv_lbOrder[j] = tmp;
            }
        }
    }
}

string suOwnerShort(int owner)
{
    if (owner == 1) {
        return "A1";
    }
    if (owner == 2) {
        return "A2";
    }
    if (owner == 3) {
        return "B1";
    }
    if (owner == 4) {
        return "B2";
    }
    if (owner == 5) {
        return "A3";
    }
    if (owner == 6) {
        return "A4";
    }
    if (owner == 7) {
        return "A5";
    }
    if (owner == 8) {
        return "B3";
    }
    if (owner == 9) {
        return "B4";
    }
    return "B5";
}

void suUpdateLeaderboard()
{
    int i;
    int owner;
    suSortLeaderboard();
    BoardItemSetText(gv_rankBoard, 1, 1, StringToText("Player"));
    BoardItemSetText(gv_rankBoard, 2, 1, StringToText("Kills"));
    for (i = 0; i < 10; i += 1) {
        owner = gv_lbOrder[i];
        BoardItemSetText(gv_rankBoard, 1, i + 2, StringToText(suOwnerShort(owner)));
        BoardItemSetText(gv_rankBoard, 2, i + 2, IntToText(gv_killsByOwner[owner]));
    }
    gv_leaderboardRows = 10;
    gv_leaderboardTop = gv_lbOrder[0];
}

void suSave()
{
    bank b;
    int i;
    b = BankLoad("@@BANK@@", 1);
    BankValueSetFromInt(b, "game", "mode", gv_mode);
    BankValueSetFromInt(b, "game", "modePicked", gv_modePicked);
    BankValueSetFromInt(b, "game", "bans", gv_bans);
    for (i = 0; i < SU_CHOICES; i += 1) {
        BankValueSetFromInt(b, "game", "banned" + IntToString(i), gv_banned[i]);
    }
    BankValueSetFromInt(b, "game", "choice", gv_choice);
    BankValueSetFromInt(b, "game", "chosen", gv_chosen);
    BankValueSetFromInt(b, "game", "spawns", gv_spawns);
    BankValueSetFromInt(b, "game", "allySpawns", gv_allySpawns);
    BankValueSetFromInt(b, "game", "enemySpawns", gv_enemySpawns);
    BankValueSetFromInt(b, "game", "kills", gv_kills);
    BankValueSetFromInt(b, "game", "minerals", gv_minerals);
    BankValueSetFromInt(b, "game", "gas", gv_gas);
    BankValueSetFromInt(b, "game", "gasIncome", gv_gasIncome);
    BankValueSetFromInt(b, "game", "gasEarned", gv_gasEarned);
    BankValueSetFromInt(b, "game", "winPoints", gv_winPoints);
    BankValueSetFromInt(b, "game", "upgrades", gv_upgrades);
    BankValueSetFromInt(b, "game", "captures", gv_captures);
    BankValueSetFromInt(b, "game", "incomeLevel", gv_incomeLevel);
    BankValueSetFromInt(b, "game", "towerIncome", suTowerIncome());
    BankValueSetFromInt(b, "game", "towersPlayer", suTowerCount(SU_TEAM_A));
    BankValueSetFromInt(b, "game", "towersEnemy", suTowerCount(SU_TEAM_B));
    BankValueSetFromInt(b, "game", "defTowersA", suTeamATowersAliveCount());
    BankValueSetFromInt(b, "game", "defTowersB", suTeamBTowersAliveCount());
    BankValueSetFromInt(b, "game", "towersLostA", gv_teamATowersLost);
    BankValueSetFromInt(b, "game", "towersLostB", gv_teamBTowersLost);
    BankValueSetFromInt(b, "game", "towerHpA", gv_teamATowerHp);
    BankValueSetFromInt(b, "game", "towerHpB", gv_teamBTowerHp);
    for (i = 0; i < SU_TOWERS; i += 1) {
        BankValueSetFromInt(b, "game", "towerProgress" + IntToString(i),
                            gv_towerProgress[i]);
    }
    BankValueSetFromInt(b, "game", "playerCoreHp", gv_playerCoreHp);
    BankValueSetFromInt(b, "game", "enemyCoreHp", gv_enemyCoreHp);
    BankValueSetFromInt(b, "game", "bossesSpawned", gv_bossesSpawned);
    BankValueSetFromInt(b, "game", "bossKills", gv_bossKills);
    BankValueSetFromInt(b, "game", "bossHp", gv_bossHp);
    BankValueSetFromInt(b, "game", "bossSpawnX", gv_bossSpawnX);
    BankValueSetFromInt(b, "game", "bossSpawnY", gv_bossSpawnY);
    BankValueSetFromInt(b, "game", "bossWave", gv_bossWave);
    BankValueSetFromInt(b, "game", "artifactEnergy", gv_artifactEnergy);
    BankValueSetFromInt(b, "game", "artifactCasts", gv_artifactCasts);
    BankValueSetFromInt(b, "game", "artifactHeals", gv_artifactHeals);
    BankValueSetFromInt(b, "game", "artifactBoosts", gv_artifactBoosts);
    BankValueSetFromInt(b, "game", "artifactBolts", gv_artifactBolts);
    BankValueSetFromInt(b, "game", "artifactLast", gv_artifactLast);
    BankValueSetFromInt(b, "game", "leaderboardRows", gv_leaderboardRows);
    BankValueSetFromInt(b, "game", "leaderboardTop", gv_leaderboardTop);
    BankValueSetFromInt(b, "game", "unitBaseLife", gv_unitBaseLife);
    BankValueSetFromInt(b, "game", "textTags", gv_textTags);
    BankValueSetFromInt(b, "game", "status", gv_status);
    BankValueSetFromInt(b, "game", "surrendered", gv_surrendered);
    BankValueSetFromInt(b, "game", "tick", gv_tick);
    BankSave(b);
    suUpdateHud();
    suUpdateLeaderboard();
}

void suShowSurrender()
{
    if (gv_status != 0) {
        return;
    }
    DialogSetVisible(gv_surrenderDlg, PlayerGroupSingle(SU_PLAYER), true);
}

void suSurrender()
{
    if (gv_status != 0) {
        return;
    }
    DialogSetVisible(gv_surrenderDlg, PlayerGroupSingle(SU_PLAYER), false);
    gv_surrendered = 1;
    gv_status = 2;
    TextTagCreate(StringToText("SURRENDER"), 24, Point(36.0, 64.0),
                  2.0, true, false, PlayerGroupSingle(SU_PLAYER));
    SoundPlayForPlayer(SoundLink("UI_BnetError", 0), SU_PLAYER,
                       PlayerGroupSingle(SU_PLAYER), 70.0, 0.0);
    gv_textTags += 1;
    suSave();
    GameOver(SU_PLAYER, c_gameOverDefeat, true, true);
}

void suArtifactCast(int kind)
{
    int i;
    fixed cur;
    fixed mx;
    if (gv_artifactEnergy < SU_ARTIFACT_COST) {
        return;
    }
    gv_artifactEnergy -= SU_ARTIFACT_COST;
    gv_artifactCasts += 1;
    gv_artifactLast = kind;
    if (kind == 1) {
        gv_artifactHeals += 1;
        if (gv_playerCore != null && gv_teamATowersAlive == 0) {
            cur = UnitGetPropertyFixed(gv_playerCore, c_unitPropLife, c_unitPropCurrent);
            mx = UnitGetPropertyFixed(gv_playerCore, c_unitPropLifeMax, false);
            cur = cur + IntToFixed(120);
            if (cur > mx) {
                cur = mx;
            }
            UnitSetPropertyFixed(gv_playerCore, c_unitPropLife, cur);
            gv_playerCoreHp = FixedToInt(cur);
        }
    }
    else if (kind == 2) {
        gv_artifactBoosts += 1;
        gv_upgrades += 1;
    }
    else {
        gv_artifactBolts += 1;
        if (gv_enemyCore != null && gv_teamBTowersAlive == 0) {
            cur = UnitGetPropertyFixed(gv_enemyCore, c_unitPropLife, c_unitPropCurrent);
            if (cur > IntToFixed(150)) {
                cur = cur - IntToFixed(150);
            }
            else {
                cur = 0.0;
            }
            UnitSetPropertyFixed(gv_enemyCore, c_unitPropLife, cur);
            gv_enemyCoreHp = FixedToInt(cur);
        }
        else {
            gv_teamBTowerHp -= 150;
            if (gv_teamBTowerHp <= 0) {
                gv_teamBTowerHp = 0;
                gv_teamBTowersAlive = 0;
                gv_teamBTowersLost = SU_TEAM_TOWERS;
                for (i = 0; i < SU_TEAM_TOWERS; i += 1) {
                    if (gv_teamBTowerUnits[i] != null) {
                        UnitRemove(gv_teamBTowerUnits[i]);
                        gv_teamBTowerUnits[i] = null;
                    }
                }
            }
        }
    }
    TextTagCreate(StringToText("ARTIFACT "), 22, Point(36.0, 64.0),
                  2.0, true, false, PlayerGroupSingle(SU_PLAYER));
    SoundPlayForPlayer(SoundLink("Alert_TerranCalldownLaunch", 0), SU_PLAYER,
                       PlayerGroupSingle(SU_PLAYER), 90.0, 0.0);
    gv_textTags += 1;
    suSave();
}

void suArtifactAuto()
{
    if (gv_artifactEnergy < SU_ARTIFACT_COST) {
        return;
    }
    if (gv_tick % 5 != 0) {
        return;
    }
    if (gv_teamATowersAlive == 0 && gv_playerCoreHp <= 300) {
        suArtifactCast(1);
    }
    else if (gv_teamBTowersAlive == 0) {
        suArtifactCast(3);
    }
    else {
        suArtifactCast(2);
    }
}

void suApplyBans()
{
    int i;
    for (i = 0; i < SU_CHOICES; i += 1) {
        gv_banned[i] = 0;
    }
    if (gv_mode == SU_MODE_STANDARD) {
        gv_banned[3] = 1;
        gv_banned[4] = 1;
        gv_banned[5] = 1;
    }
    else if (gv_mode == SU_MODE_BLITZ) {
        gv_banned[1] = 1;
        gv_banned[2] = 1;
        gv_banned[3] = 1;
    }
    else if (gv_mode == SU_MODE_ECONOMY) {
        gv_banned[2] = 1;
        gv_banned[4] = 1;
        gv_banned[5] = 1;
    }
    else if (gv_mode == SU_MODE_SIEGE) {
        gv_banned[1] = 1;
        gv_banned[3] = 1;
        gv_banned[5] = 1;
    }
    else {
        gv_banned[1] = 1;
        gv_banned[2] = 1;
        gv_banned[4] = 1;
    }
    if (gv_banned[SU_DEFAULT_CHOICE] != 0) {
        gv_banned[SU_DEFAULT_CHOICE] = 0;
        for (i = 0; i < SU_CHOICES; i += 1) {
            if (i != SU_DEFAULT_CHOICE && gv_banned[i] == 0) {
                gv_banned[i] = 1;
                break;
            }
        }
    }
    gv_bans = 3;
}

void suUpdatePickButtons()
{
    int i;
    for (i = 0; i < SU_CHOICES; i += 1) {
        if (gv_banned[i] != 0) {
            libNtve_gf_SetDialogItemText(gv_btnPick[i], StringToText("BANNED"),
                                         PlayerGroupSingle(SU_PLAYER));
        }
        else {
            libNtve_gf_SetDialogItemText(gv_btnPick[i], StringToText(gv_choices[i]),
                                         PlayerGroupSingle(SU_PLAYER));
        }
    }
}

int suFirstAllowed()
{
    int i;
    for (i = 0; i < SU_CHOICES; i += 1) {
        if (gv_banned[i] == 0) {
            return i;
        }
    }
    return 0;
}

void suPickMode(int idx)
{
    if (gv_modePicked != 0 || idx < 0 || idx >= SU_MODES) {
        return;
    }
    gv_mode = idx + 1;
    gv_modePicked = 1;
    TextTagCreate(StringToText("MODE ") + StringToText(suModeName()), 24,
                  Point(36.0, 64.0), 3.0, true, false,
                  PlayerGroupSingle(SU_PLAYER));
    SoundPlayForPlayer(SoundLink("UI_Pickup_Equipment", 0), SU_PLAYER,
                       PlayerGroupSingle(SU_PLAYER), 80.0, 0.0);
    gv_textTags += 1;
    if (gv_mode == SU_MODE_ECONOMY) {
        gv_minerals += 300;
    }
    if (gv_mode == SU_MODE_SIEGE) {
        gv_teamATowerHp = 500;
        gv_teamBTowerHp = 500;
    }
    suApplyBans();
    suUpdatePickButtons();
    DialogSetTitle(gv_dlg, StringToText("Mode: ") + StringToText(suModeName()));
    DialogSetVisible(gv_modeDlg, PlayerGroupSingle(SU_PLAYER), false);
    DialogSetVisible(gv_dlg, PlayerGroupSingle(SU_PLAYER), true);
    suSave();
}

void suPick(int idx)
{
    if (gv_modePicked == 0 || gv_chosen != 0 || idx < 0 || idx >= SU_CHOICES) {
        return;
    }
    if (gv_banned[idx] != 0) {
        return;
    }
    gv_choice = idx + 1;
    gv_unit = gv_choices[idx];
    gv_chosen = 1;
    DialogSetTitle(gv_dlg, StringToText("Unit: ") + StringToText(gv_unit));
    suSave();
}

void suUpgrade()
{
    if (gv_minerals < SU_UPGRADE_COST) {
        return;
    }
    if (gv_gas < 5) {
        return;
    }
    gv_minerals -= SU_UPGRADE_COST;
    gv_gas -= 5;
    gv_upgrades += 1;
    suSave();
}

void suIncomeUpgrade()
{
    if (gv_incomeLevel >= 3) {
        return;
    }
    if (gv_minerals < SU_INCOME_COST) {
        return;
    }
    if (gv_gas < 5) {
        return;
    }
    gv_minerals -= SU_INCOME_COST;
    gv_gas -= 5;
    gv_incomeLevel += 1;
    suSave();
}

void suOrderTarget(unit u, unit target)
{
    if (u == null || target == null) {
        return;
    }
    if (UnitIsAlive(u) && UnitIsAlive(target)) {
        UnitIssueOrder(u, OrderTargetingUnit(AbilityCommand("attack", 0), target),
                       c_orderQueueReplace);
    }
}

void suOrderNearest(unit u)
{
    int i;
    int n;
    unit e;
    unit best;
    unit target;
    fixed dx;
    fixed dy;
    fixed d2;
    fixed bestd;
    int team;
    if (u == null || !UnitIsAlive(u)) {
        return;
    }
    team = suTeamOf(UnitGetOwner(u));
    best = null;
    bestd = 1000000.0;
    n = UnitGroupCount(gv_playerUnits, c_unitCountAll);
    for (i = 1; i <= n; i += 1) {
        e = UnitGroupUnit(gv_playerUnits, i);
        if (e != null && UnitIsAlive(e) && suTeamOf(UnitGetOwner(e)) != team) {
            dx = PointGetX(UnitGetPosition(u)) - PointGetX(UnitGetPosition(e));
            dy = PointGetY(UnitGetPosition(u)) - PointGetY(UnitGetPosition(e));
            d2 = dx * dx + dy * dy;
            if (d2 < bestd) {
                best = e;
                bestd = d2;
            }
        }
    }
    n = UnitGroupCount(gv_enemyUnits, c_unitCountAll);
    for (i = 1; i <= n; i += 1) {
        e = UnitGroupUnit(gv_enemyUnits, i);
        if (e != null && UnitIsAlive(e) && suTeamOf(UnitGetOwner(e)) != team) {
            dx = PointGetX(UnitGetPosition(u)) - PointGetX(UnitGetPosition(e));
            dy = PointGetY(UnitGetPosition(u)) - PointGetY(UnitGetPosition(e));
            d2 = dx * dx + dy * dy;
            if (d2 < bestd) {
                best = e;
                bestd = d2;
            }
        }
    }
    n = UnitGroupCount(gv_bossUnits, c_unitCountAll);
    for (i = 1; i <= n; i += 1) {
        e = UnitGroupUnit(gv_bossUnits, i);
        if (e != null && UnitIsAlive(e) && suTeamOf(UnitGetOwner(e)) != team) {
            dx = PointGetX(UnitGetPosition(u)) - PointGetX(UnitGetPosition(e));
            dy = PointGetY(UnitGetPosition(u)) - PointGetY(UnitGetPosition(e));
            d2 = dx * dx + dy * dy;
            if (d2 < bestd) {
                best = e;
                bestd = d2;
            }
        }
    }
    if (best != null && bestd <= 625.0) {
        suOrderTarget(u, best);
        return;
    }
    target = suNearestEnemyTower(u);
    if (target != null) {
        suOrderTarget(u, target);
        return;
    }
    target = suEnemyCore(u);
    if (target != null) {
        suOrderTarget(u, target);
    }
}

unit suSpawnBossAt(int hp, fixed x, fixed y)
{
    point p;
    unit u;
    unitgroup ug;
    p = Point(x, y);
    ug = UnitCreate(1, "Ultralisk", c_unitCreateIgnorePlacement, 0, p, 0.0);
    u = UnitGroupUnit(ug, 1);
    if (u == null) {
        return null;
    }
    UnitSetPropertyFixed(u, c_unitPropLifeMax, IntToFixed(hp));
    UnitSetPropertyFixed(u, c_unitPropLife, IntToFixed(hp));
    UnitGroupAdd(gv_bossUnits, u);
    gv_bossesSpawned += 1;
    suOrderNearest(u);
    return u;
}

void suSpawnBoss()
{
    int hp;
    fixed sx;
    if ((gv_boss != null && UnitIsAlive(gv_boss))
        || (gv_boss2 != null && UnitIsAlive(gv_boss2))) {
        return;
    }
    gv_bossWave += 1;
    sx = 64.0;
    if (suTowerCount(SU_TEAM_A) + 1 < suTowerCount(SU_TEAM_B)) {
        sx = 52.0;
    }
    else if (suTowerCount(SU_TEAM_B) + 1 < suTowerCount(SU_TEAM_A)) {
        sx = 76.0;
    }
    gv_bossSpawnX = FixedToInt(sx);
    if (gv_bossWave % 2 == 0) {
        // 偶数轮：上下边路 2 个低级 Boss，各 +10；属性随轮次成长。
        hp = SU_BOSS_HP + (gv_bossWave - 1) * (SU_BOSS_HP / 10);
        if (gv_mode == SU_MODE_BOSS) {
            hp = hp * 3 / 2;
        }
        gv_bossReward = 10;
        gv_boss = suSpawnBossAt(hp, sx, 52.0);
        gv_boss2 = suSpawnBossAt(hp, sx, 76.0);
        gv_bossSpawnY = 52;
    }
    else {
        // 奇数轮：中路 1 个；第一轮低级，之后高级（+20）；属性随轮次成长。
        hp = SU_BOSS_HP + (gv_bossWave - 1) * (SU_BOSS_HP / 10);
        if (gv_bossWave == 1) {
            gv_bossReward = 10;
        }
        else {
            hp = SU_BOSS_HP * 3 / 2 + (gv_bossWave - 1) * (SU_BOSS_HP / 10);
            gv_bossReward = 20;
        }
        if (gv_mode == SU_MODE_BOSS) {
            hp = hp * 3 / 2;
        }
        gv_boss = suSpawnBossAt(hp, sx, 64.0);
        gv_boss2 = null;
        gv_bossSpawnY = 64;
    }
    gv_bossHp = hp;
}

void suSpawnPlayer()
{
    point p;
    unit u;
    unitgroup ug;
    fixed hp;
    fixed baseHp;
    p = Point(36.0, 64.0);
    ug = UnitCreate(1, gv_unit, c_unitCreateIgnorePlacement, SU_PLAYER, p, 0.0);
    u = UnitGroupUnit(ug, 1);
    if (u == null) {
        return;
    }
    baseHp = UnitGetPropertyFixed(u, c_unitPropLifeMax, false);
    if (gv_unitBaseLife == 0) {
        gv_unitBaseLife = FixedToInt(baseHp);
    }
    hp = baseHp + IntToFixed(gv_upgrades * 10);
    UnitSetPropertyFixed(u, c_unitPropLifeMax, hp);
    UnitSetPropertyFixed(u, c_unitPropLife, hp);
    UnitGroupAdd(gv_playerUnits, u);
    suOrderNearest(u);
    gv_spawns += 1;
}

void suSpawnAllyFor(int owner, fixed y)
{
    point p;
    unit u;
    unitgroup ug;
    fixed hp;
    p = Point(34.0, y);
    ug = UnitCreate(1, gv_unit, c_unitCreateIgnorePlacement, owner, p, 0.0);
    u = UnitGroupUnit(ug, 1);
    if (u == null) {
        return;
    }
    hp = UnitGetPropertyFixed(u, c_unitPropLifeMax, false) + IntToFixed(gv_upgrades * 10);
    UnitSetPropertyFixed(u, c_unitPropLifeMax, hp);
    UnitSetPropertyFixed(u, c_unitPropLife, hp);
    UnitGroupAdd(gv_playerUnits, u);
    suOrderNearest(u);
    gv_allySpawns += 1;
}

void suSpawnAlly()
{
    suSpawnAllyFor(SU_ALLY, 52.0);
    suSpawnAllyFor(SU_ALLY2, 58.0);
    suSpawnAllyFor(SU_ALLY3, 70.0);
    suSpawnAllyFor(SU_ALLY4, 76.0);
}

void suSpawnEnemyFor(int owner, fixed y, string enemyType)
{
    point p;
    unit u;
    unitgroup ug;
    p = Point(94.0, y);
    ug = UnitCreate(1, enemyType, c_unitCreateIgnorePlacement, owner, p, 0.0);
    u = UnitGroupUnit(ug, 1);
    if (u == null) {
        return;
    }
    UnitGroupAdd(gv_enemyUnits, u);
    suOrderNearest(u);
    gv_enemySpawns += 1;
}

void suSpawnEnemy()
{
    string enemyType;
    if (gv_tick < 30) {
        enemyType = "Marine";
    }
    else {
        enemyType = "Marauder";
    }
    suSpawnEnemyFor(SU_ENEMY1, 52.0, enemyType);
    suSpawnEnemyFor(SU_ENEMY2, 58.0, enemyType);
    suSpawnEnemyFor(SU_ENEMY3, 64.0, enemyType);
    suSpawnEnemyFor(SU_ENEMY4, 70.0, enemyType);
    suSpawnEnemyFor(SU_ENEMY5, 76.0, enemyType);
}

int suAlive(unitgroup ug)
{
    return UnitGroupCount(ug, c_unitCountAlive);
}

void suRetargetAll()
{
    int i;
    int n;
    unit u;
    n = UnitGroupCount(gv_playerUnits, c_unitCountAll);
    for (i = 1; i <= n; i += 1) {
        u = UnitGroupUnit(gv_playerUnits, i);
        suOrderNearest(u);
    }
    n = UnitGroupCount(gv_enemyUnits, c_unitCountAll);
    for (i = 1; i <= n; i += 1) {
        u = UnitGroupUnit(gv_enemyUnits, i);
        suOrderNearest(u);
    }
    n = UnitGroupCount(gv_bossUnits, c_unitCountAll);
    for (i = 1; i <= n; i += 1) {
        u = UnitGroupUnit(gv_bossUnits, i);
        suOrderNearest(u);
    }
}

bool suTick(bool testConds, bool runActions)
{
    if (!runActions) {
        return true;
    }
    if (gv_status != 0) {
        return true;
    }
    gv_tick += 1;
    if (SU_SURRENDER_AFTER > 0 && gv_tick >= SU_SURRENDER_AFTER) {
        suSurrender();
        return true;
    }
    if (gv_modePicked == 0) {
        if (gv_tick >= 2) {
            suPickMode(SU_DEFAULT_MODE - 1);
        }
        suSave();
        return true;
    }
    if (gv_chosen == 0) {
        if (gv_tick >= 4) {
            if (gv_banned[SU_DEFAULT_CHOICE] == 0) {
                suPick(SU_DEFAULT_CHOICE);
            }
            else {
                suPick(suFirstAllowed());
            }
        }
        suSave();
        return true;
    }
    gv_minerals += 5;
    gv_minerals += suTowerIncome();
    if (gv_tick % 15 == 0) {
        gv_gasIncome = suGasIncome();
        if (gv_mode == SU_MODE_ECONOMY) {
            gv_gasIncome += 2;
        }
        gv_gas += gv_gasIncome;
        gv_gasEarned += gv_gasIncome;
    }
    if (gv_tick % suPlayerSpawnInterval() == 0) {
        suSpawnPlayer();
    }
    if (gv_tick % suAllySpawnInterval() == 0) {
        suSpawnAlly();
    }
    if (gv_tick % suEnemySpawnInterval() == 0) {
        suSpawnEnemy();
    }
    if (gv_tick % suBossInterval() == 0) {
        suSpawnBoss();
    }
    suArtifactAuto();
    suUpdateTowers();
    suDamageTowers();
    gv_teamATowersAlive = suTeamATowersAliveCount();
    gv_teamBTowersAlive = suTeamBTowersAliveCount();
    if (gv_teamATowersAlive + gv_teamATowersLost < SU_TEAM_TOWERS) {
        gv_teamATowersLost = SU_TEAM_TOWERS - gv_teamATowersAlive;
    }
    if (gv_teamBTowersAlive + gv_teamBTowersLost < SU_TEAM_TOWERS) {
        gv_teamBTowersLost = SU_TEAM_TOWERS - gv_teamBTowersAlive;
    }
    suShieldCores();
    if (gv_tick >= SU_WIN_SECONDS) {
        gv_winPoints += suTowerCount(SU_TEAM_A) * 2;
    }
    if (gv_tick % 2 == 0) {
        suRetargetAll();
    }
    if (gv_tick % 15 == 0 && gv_minerals >= SU_UPGRADE_COST) {
        suUpgrade();
    }
    if (gv_tick % 20 == 0 && gv_incomeLevel < 3 && gv_minerals >= SU_INCOME_COST) {
        suIncomeUpgrade();
    }
    if (gv_playerCore != null) {
        if (gv_teamATowersAlive > 0) {
            gv_playerCoreHp = SU_CORE_HP;
        }
        else {
            gv_playerCoreHp = FixedToInt(UnitGetPropertyFixed(gv_playerCore, c_unitPropLife,
                                                              c_unitPropCurrent));
        }
    }
    if (gv_enemyCore != null) {
        if (gv_teamBTowersAlive > 0) {
            gv_enemyCoreHp = SU_ENEMY_CORE_HP;
        }
        else {
            gv_enemyCoreHp = FixedToInt(UnitGetPropertyFixed(gv_enemyCore, c_unitPropLife,
                                                             c_unitPropCurrent));
        }
    }
    if (gv_boss != null && UnitIsAlive(gv_boss)) {
        gv_bossHp = FixedToInt(UnitGetPropertyFixed(gv_boss, c_unitPropLife,
                                                    c_unitPropCurrent));
    }
    else if (gv_boss2 != null && UnitIsAlive(gv_boss2)) {
        gv_bossHp = FixedToInt(UnitGetPropertyFixed(gv_boss2, c_unitPropLife,
                                                    c_unitPropCurrent));
    }
    else {
        gv_bossHp = 0;
    }
    if (gv_enemyCoreHp <= 0 || gv_winPoints >= SU_WIN_POINTS) {
        gv_status = 1;
        suSave();
        GameOver(SU_PLAYER, c_gameOverVictory, true, true);
        return true;
    }
    if (gv_playerCoreHp <= 0) {
        gv_status = 2;
        suSave();
        GameOver(SU_PLAYER, c_gameOverDefeat, true, true);
        return true;
    }
    if (gv_tick >= SU_MAX_SECONDS) {
        gv_status = 3;
        suSave();
        return true;
    }
    suSave();
    return true;
}

bool suDeath(bool testConds, bool runActions)
{
    unit u;
    int src;
    if (!runActions) {
        return true;
    }
    u = EventUnit();
    if (u == null) {
        return true;
    }
    src = EventUnitDamageSourcePlayer();
    if (u == gv_boss) {
        gv_bossKills += 1;
        if (src >= 1 && src <= 10) {
            gv_killsByOwner[src] += 1;
        }
        gv_gas += gv_bossReward;
        gv_gasEarned += gv_bossReward;
        gv_winPoints += gv_bossReward;
        gv_artifactEnergy += gv_bossReward;
        if (gv_artifactEnergy > SU_ARTIFACT_MAX) {
            gv_artifactEnergy = SU_ARTIFACT_MAX;
        }
        TextTagCreate(StringToText("BOSS +") + IntToText(gv_bossReward), 20,
                      UnitGetPosition(u), 2.0, true, false,
                      PlayerGroupSingle(SU_PLAYER));
        SoundPlayForPlayer(SoundLink("UI_Pickup_Equipment", 0), SU_PLAYER,
                           PlayerGroupSingle(SU_PLAYER), 90.0, 0.0);
        gv_textTags += 1;
        gv_boss = gv_boss2;
        gv_boss2 = null;
        gv_bossHp = 0;
    }
    else if (u == gv_boss2) {
        gv_bossKills += 1;
        if (src >= 1 && src <= 10) {
            gv_killsByOwner[src] += 1;
        }
        gv_gas += gv_bossReward;
        gv_gasEarned += gv_bossReward;
        gv_winPoints += gv_bossReward;
        gv_artifactEnergy += gv_bossReward;
        if (gv_artifactEnergy > SU_ARTIFACT_MAX) {
            gv_artifactEnergy = SU_ARTIFACT_MAX;
        }
        TextTagCreate(StringToText("BOSS +") + IntToText(gv_bossReward), 20,
                      UnitGetPosition(u), 2.0, true, false,
                      PlayerGroupSingle(SU_PLAYER));
        SoundPlayForPlayer(SoundLink("UI_Pickup_Equipment", 0), SU_PLAYER,
                           PlayerGroupSingle(SU_PLAYER), 90.0, 0.0);
        gv_textTags += 1;
        gv_boss2 = null;
        gv_bossHp = 0;
    }
    if (suTeamOf(UnitGetOwner(u)) == SU_TEAM_B && u != gv_enemyCore) {
        gv_kills += 1;
        if (src >= 1 && src <= 10) {
            gv_killsByOwner[src] += 1;
        }
        gv_gas += 2;
        gv_gasEarned += 2;
        gv_winPoints += 1;
        TextTagCreate(StringToText("+2 gas"), 18, UnitGetPosition(u),
                      1.5, true, false, PlayerGroupSingle(SU_PLAYER));
        gv_textTags += 1;
    }
    return true;
}

bool suHandler(bool testConds, bool runActions)
{
    int c;
    if (!runActions) {
        return true;
    }
    c = EventDialogControl();
    if (c == gv_btnMode[0]) {
        suPickMode(0);
    }
    else if (c == gv_btnMode[1]) {
        suPickMode(1);
    }
    else if (c == gv_btnMode[2]) {
        suPickMode(2);
    }
    else if (c == gv_btnMode[3]) {
        suPickMode(3);
    }
    else if (c == gv_btnMode[4]) {
        suPickMode(4);
    }
    else if (c == gv_btnPick[0]) {
        suPick(0);
    }
    else if (c == gv_btnPick[1]) {
        suPick(1);
    }
    else if (c == gv_btnPick[2]) {
        suPick(2);
    }
    else if (c == gv_btnPick[3]) {
        suPick(3);
    }
    else if (c == gv_btnPick[4]) {
        suPick(4);
    }
    else if (c == gv_btnPick[5]) {
        suPick(5);
    }
    else if (c == gv_btnUpgrade) {
        suUpgrade();
    }
    else if (c == gv_btnTech) {
        suIncomeUpgrade();
    }
    else if (c == gv_btnSurrender) {
        suShowSurrender();
    }
    else if (c == gv_btnSurrenderYes) {
        suSurrender();
    }
    else if (c == gv_btnSurrenderNo) {
        DialogSetVisible(gv_surrenderDlg, PlayerGroupSingle(SU_PLAYER), false);
    }
    else if (c == gv_btnArtifact[0]) {
        suArtifactCast(1);
    }
    else if (c == gv_btnArtifact[1]) {
        suArtifactCast(2);
    }
    else if (c == gv_btnArtifact[2]) {
        suArtifactCast(3);
    }
    return true;
}

void suInit()
{
    int i;
    int j;
    unitgroup ug;
    unit u;
    suInitChoices();
    gv_choice = 0;
    gv_chosen = 0;
    gv_mode = SU_MODE_STANDARD;
    gv_modePicked = 0;
    gv_bans = 0;
    for (i = 0; i < SU_CHOICES; i += 1) {
        gv_banned[i] = 0;
    }
    gv_spawns = 0;
    gv_allySpawns = 0;
    gv_enemySpawns = 0;
    gv_kills = 0;
    gv_minerals = SU_START_MINERALS;
    gv_gas = 0;
    gv_gasIncome = 0;
    gv_gasEarned = 0;
    gv_winPoints = 0;
    gv_upgrades = 0;
    gv_incomeLevel = 1;
    gv_captures = 0;
    gv_tick = 0;
    gv_status = 0;
    gv_surrendered = 0;
    gv_playerCoreHp = SU_CORE_HP;
    gv_enemyCoreHp = SU_ENEMY_CORE_HP;
    gv_teamATowersAlive = SU_TEAM_TOWERS;
    gv_teamBTowersAlive = SU_TEAM_TOWERS;
    gv_teamATowersLost = 0;
    gv_teamBTowersLost = 0;
    gv_teamATowerHp = 800;
    gv_teamBTowerHp = 800;
    gv_teamACoreOpen = 0;
    gv_teamBCoreOpen = 0;
    for (i = 0; i < SU_TEAM_TOWERS; i += 1) {
        gv_teamATowerUnits[i] = null;
        gv_teamBTowerUnits[i] = null;
    }
    gv_playerUnits = UnitGroupEmpty();
    gv_enemyUnits = UnitGroupEmpty();
    gv_bossUnits = UnitGroupEmpty();
    gv_towerUnits = UnitGroupEmpty();
    gv_boss = null;
    gv_boss2 = null;
    gv_bossWave = 0;
    gv_bossReward = 10;
    gv_bossesSpawned = 0;
    gv_bossKills = 0;
    gv_bossHp = 0;
    gv_bossSpawnX = 64;
    gv_bossSpawnY = 64;
    gv_artifactEnergy = SU_ARTIFACT_COST;
    gv_artifactCasts = 0;
    gv_artifactHeals = 0;
    gv_artifactBoosts = 0;
    gv_artifactBolts = 0;
    gv_artifactLast = 0;
    gv_unitBaseLife = 0;
    gv_textTags = 0;
    gv_leaderboardRows = 0;
    gv_leaderboardTop = 0;
    for (i = 0; i < 11; i += 1) {
        gv_killsByOwner[i] = 0;
    }
    gv_towerX[0] = 44.0;
    gv_towerY[0] = 40.0;
    gv_towerX[1] = 84.0;
    gv_towerY[1] = 40.0;
    gv_towerX[2] = 44.0;
    gv_towerY[2] = 64.0;
    gv_towerX[3] = 84.0;
    gv_towerY[3] = 64.0;
    gv_towerX[4] = 44.0;
    gv_towerY[4] = 88.0;
    gv_towerX[5] = 84.0;
    gv_towerY[5] = 88.0;
    for (i = 0; i < SU_TOWERS; i += 1) {
        gv_towerOwner[i] = 0;
        gv_towerProgress[i] = 0;
        ug = UnitCreate(1, "XelNagaTower", c_unitCreateIgnorePlacement, 0,
                        Point(gv_towerX[i], gv_towerY[i]), 0.0);
        u = UnitGroupUnit(ug, 1);
        if (u != null) {
            UnitGroupAdd(gv_towerUnits, u);
        }
    }
    gv_teamAOwners[0] = SU_PLAYER;
    gv_teamAOwners[1] = SU_ALLY;
    gv_teamAOwners[2] = SU_ALLY2;
    gv_teamAOwners[3] = SU_ALLY3;
    gv_teamAOwners[4] = SU_ALLY4;
    gv_teamBOwners[0] = SU_ENEMY1;
    gv_teamBOwners[1] = SU_ENEMY2;
    gv_teamBOwners[2] = SU_ENEMY3;
    gv_teamBOwners[3] = SU_ENEMY4;
    gv_teamBOwners[4] = SU_ENEMY5;
    for (i = 0; i <= 15; i += 1) {
        for (j = 0; j < 5; j += 1) {
            libNtve_gf_SetAlliance(gv_teamAOwners[j], i,
                                   libNtve_ge_AllianceSetting_Enemy);
            libNtve_gf_SetAlliance(i, gv_teamAOwners[j],
                                   libNtve_ge_AllianceSetting_Enemy);
            libNtve_gf_SetAlliance(gv_teamBOwners[j], i,
                                   libNtve_ge_AllianceSetting_Enemy);
            libNtve_gf_SetAlliance(i, gv_teamBOwners[j],
                                   libNtve_ge_AllianceSetting_Enemy);
        }
    }
    for (i = 0; i < 5; i += 1) {
        for (j = 0; j < 5; j += 1) {
            libNtve_gf_SetAlliance(gv_teamAOwners[i], gv_teamAOwners[j],
                                   libNtve_ge_AllianceSetting_Ally);
            libNtve_gf_SetAlliance(gv_teamBOwners[i], gv_teamBOwners[j],
                                   libNtve_ge_AllianceSetting_Ally);
        }
    }
    ug = UnitCreate(1, "CommandCenter", c_unitCreateIgnorePlacement, SU_PLAYER,
                    Point(26.0, 64.0), 0.0);
    gv_playerCore = UnitGroupUnit(ug, 1);
    UnitSetPropertyFixed(gv_playerCore, c_unitPropLifeMax, IntToFixed(SU_CORE_HP));
    UnitSetPropertyFixed(gv_playerCore, c_unitPropLife, IntToFixed(SU_CORE_HP));
    ug = UnitCreate(1, "CommandCenter", c_unitCreateIgnorePlacement, SU_ENEMY1,
                    Point(102.0, 64.0), 0.0);
    gv_enemyCore = UnitGroupUnit(ug, 1);
    UnitSetPropertyFixed(gv_enemyCore, c_unitPropLifeMax, IntToFixed(SU_ENEMY_CORE_HP));
    UnitSetPropertyFixed(gv_enemyCore, c_unitPropLife, IntToFixed(SU_ENEMY_CORE_HP));
    ug = UnitCreate(1, "PhotonCannon", c_unitCreateIgnorePlacement, SU_PLAYER,
                    Point(32.0, 58.0), 0.0);
    gv_teamATowerUnits[0] = UnitGroupUnit(ug, 1);
    ug = UnitCreate(1, "PhotonCannon", c_unitCreateIgnorePlacement, SU_PLAYER,
                    Point(32.0, 70.0), 0.0);
    gv_teamATowerUnits[1] = UnitGroupUnit(ug, 1);
    ug = UnitCreate(1, "PhotonCannon", c_unitCreateIgnorePlacement, SU_PLAYER,
                    Point(32.0, 52.0), 0.0);
    gv_teamATowerUnits[2] = UnitGroupUnit(ug, 1);
    ug = UnitCreate(1, "PhotonCannon", c_unitCreateIgnorePlacement, SU_PLAYER,
                    Point(32.0, 76.0), 0.0);
    gv_teamATowerUnits[3] = UnitGroupUnit(ug, 1);
    ug = UnitCreate(1, "PhotonCannon", c_unitCreateIgnorePlacement, SU_ENEMY1,
                    Point(96.0, 58.0), 0.0);
    gv_teamBTowerUnits[0] = UnitGroupUnit(ug, 1);
    ug = UnitCreate(1, "PhotonCannon", c_unitCreateIgnorePlacement, SU_ENEMY1,
                    Point(96.0, 70.0), 0.0);
    gv_teamBTowerUnits[1] = UnitGroupUnit(ug, 1);
    ug = UnitCreate(1, "PhotonCannon", c_unitCreateIgnorePlacement, SU_ENEMY1,
                    Point(96.0, 52.0), 0.0);
    gv_teamBTowerUnits[2] = UnitGroupUnit(ug, 1);
    ug = UnitCreate(1, "PhotonCannon", c_unitCreateIgnorePlacement, SU_ENEMY1,
                    Point(96.0, 76.0), 0.0);
    gv_teamBTowerUnits[3] = UnitGroupUnit(ug, 1);
    UnitCreate(1, "Pylon", c_unitCreateIgnorePlacement, SU_PLAYER,
               Point(30.0, 64.0), 0.0);
    UnitCreate(1, "Pylon", c_unitCreateIgnorePlacement, SU_ENEMY1,
               Point(98.0, 64.0), 0.0);
    for (i = 0; i < SU_TEAM_TOWERS; i += 1) {
        if (gv_teamATowerUnits[i] != null) {
            UnitSetPropertyFixed(gv_teamATowerUnits[i], c_unitPropLifeMax, IntToFixed(200));
            UnitSetPropertyFixed(gv_teamATowerUnits[i], c_unitPropLife, IntToFixed(200));
            UnitGroupAdd(gv_playerUnits, gv_teamATowerUnits[i]);
        }
        if (gv_teamBTowerUnits[i] != null) {
            UnitSetPropertyFixed(gv_teamBTowerUnits[i], c_unitPropLifeMax, IntToFixed(200));
            UnitSetPropertyFixed(gv_teamBTowerUnits[i], c_unitPropLife, IntToFixed(200));
            UnitGroupAdd(gv_enemyUnits, gv_teamBTowerUnits[i]);
        }
    }

    gv_board = BoardCreate(2, 17, StringToText("Single Unit Battle 5v5"), Color(100.0, 100.0, 100.0));
    BoardSetAnchor(gv_board, c_anchorTopLeft, 0, 0);
    BoardPlayerAdd(gv_board, SU_PLAYER);
    gv_rankBoard = BoardCreate(2, 11, StringToText("Player Kills"), Color(100.0, 100.0, 100.0));
    BoardSetAnchor(gv_rankBoard, c_anchorTopRight, -10, 0);
    BoardPlayerAdd(gv_rankBoard, SU_PLAYER);

    gv_modeDlg = DialogCreate(400, 320, c_anchorCenter, 312, -200, true);
    DialogSetTitle(gv_modeDlg, StringToText("Select Mode (5)"));
    for (i = 0; i < SU_MODES; i += 1) {
        gv_btnMode[i] = libNtve_gf_CreateDialogItemButton(
            gv_modeDlg, 360, 34, c_anchorTop, 0, 50 + i * 44,
            StringToText("Mode"), StringToText("Mode"), "");
    }
    libNtve_gf_SetDialogItemText(gv_btnMode[0], StringToText("Standard - balanced"),
                                 PlayerGroupSingle(SU_PLAYER));
    libNtve_gf_SetDialogItemText(gv_btnMode[1], StringToText("Blitz - faster spawns"),
                                 PlayerGroupSingle(SU_PLAYER));
    libNtve_gf_SetDialogItemText(gv_btnMode[2], StringToText("Economy - +300 start"),
                                 PlayerGroupSingle(SU_PLAYER));
    libNtve_gf_SetDialogItemText(gv_btnMode[3], StringToText("Siege - weaker towers"),
                                 PlayerGroupSingle(SU_PLAYER));
    libNtve_gf_SetDialogItemText(gv_btnMode[4], StringToText("Boss Rush - 30s bosses"),
                                 PlayerGroupSingle(SU_PLAYER));
    DialogSetVisible(gv_modeDlg, PlayerGroupSingle(SU_PLAYER), true);

    gv_dlg = DialogCreate(360, 420, c_anchorCenter, 312, -200, true);
    DialogSetTitle(gv_dlg, StringToText("Pick Unit Once"));
    for (i = 0; i < SU_CHOICES; i += 1) {
        gv_btnPick[i] = libNtve_gf_CreateDialogItemButton(
            gv_dlg, 320, 30, c_anchorTop, 0, 70 + i * 36,
            StringToText("Pick"), StringToText(gv_choices[i]), "");
    }
    gv_btnUpgrade = libNtve_gf_CreateDialogItemButton(
        gv_dlg, 208, 30, c_anchorTop, -54, 292,
        StringToText("+10 HP per unit"), StringToText("Upgrade - 100"), "");
    gv_btnSurrender = libNtve_gf_CreateDialogItemButton(
        gv_dlg, 104, 30, c_anchorTop, 108, 292,
        StringToText("Give up this match"), StringToText("Give Up"), "");
    gv_btnTech = libNtve_gf_CreateDialogItemButton(
        gv_dlg, 320, 30, c_anchorTop, 0, 330,
        StringToText("+1 income per tower"), StringToText("Income Tech - 150"), "");
    gv_btnArtifact[0] = libNtve_gf_CreateDialogItemButton(
        gv_dlg, 104, 30, c_anchorTop, -108, 368,
        StringToText("Heal core 120"), StringToText("Heal"), "");
    gv_btnArtifact[1] = libNtve_gf_CreateDialogItemButton(
        gv_dlg, 104, 30, c_anchorTop, 0, 368,
        StringToText("+1 spawn upgrade"), StringToText("Boost"), "");
    gv_btnArtifact[2] = libNtve_gf_CreateDialogItemButton(
        gv_dlg, 104, 30, c_anchorTop, 108, 368,
        StringToText("Hit enemy core/tower"), StringToText("Bolt"), "");
    DialogSetVisible(gv_dlg, PlayerGroupSingle(SU_PLAYER), false);

    gv_surrenderDlg = DialogCreate(320, 180, c_anchorCenter, 0, 0, true);
    DialogSetTitle(gv_surrenderDlg, StringToText("Surrender?"));
    gv_btnSurrenderYes = libNtve_gf_CreateDialogItemButton(
        gv_surrenderDlg, 120, 30, c_anchorTop, -65, 90,
        StringToText("Confirm surrender"), StringToText("Yes"), "");
    gv_btnSurrenderNo = libNtve_gf_CreateDialogItemButton(
        gv_surrenderDlg, 120, 30, c_anchorTop, 65, 90,
        StringToText("Keep playing"), StringToText("No"), "");
    DialogSetVisible(gv_surrenderDlg, PlayerGroupSingle(SU_PLAYER), false);

    CameraPan(SU_PLAYER, Point(64.0, 64.0), 0.0, -1, 10.0, false);
    gt_tick = TriggerCreate("suTick");
    TriggerAddEventTimePeriodic(gt_tick, 1.0, c_timeGame);
    gt_death = TriggerCreate("suDeath");
    TriggerAddEventUnitDied(gt_death, null);
    suSave();
}

void InitGlobals()
{
}

void InitLibs()
{
    libNtve_InitLib();
}

void InitTriggers()
{
    suInit();
}

void InitMap()
{
    InitLibs();
    InitGlobals();
    InitTriggers();
}
'''


def generate_script(plan: dict) -> str:
    gameplay = plan["gameplay"]
    unit_name = str(gameplay.get("unit", "Marine"))
    choices = [item[0] for item in SINGLE_UNITS]
    if unit_name not in choices:
        raise ValueError("single_unit 只支持 %s" % ", ".join(choices))
    tokens = {
        "@@BANK@@": str(plan["script"]["bank"]),
        "@@START_MINERALS@@": str(int(gameplay.get("start_minerals", 200))),
        "@@SPAWN_SECONDS@@": str(int(gameplay.get("spawn_seconds", 4))),
        "@@ENEMY_SPAWN_SECONDS@@": str(int(gameplay.get("enemy_spawn_seconds", 5))),
        "@@ALLY_SPAWN_SECONDS@@": str(int(gameplay.get("ally_spawn_seconds", 10))),
        "@@UPGRADE_COST@@": str(int(gameplay.get("upgrade_cost", 100))),
        "@@INCOME_COST@@": str(int(gameplay.get("income_upgrade_cost", 150))),
        "@@DEFAULT_CHOICE@@": str(choices.index(unit_name)),
        "@@DEFAULT_MODE@@": str(int(gameplay.get("mode_id", 1))),
        "@@MAX_SECONDS@@": str(int(gameplay.get("max_seconds", 90))),
        "@@CORE_HP@@": str(int(gameplay.get("core_hp", 800))),
        "@@ENEMY_CORE_HP@@": str(int(gameplay.get("enemy_core_hp", 500))),
        "@@WIN_SECONDS@@": str(int(gameplay.get("win_seconds", 2700))),
        "@@WIN_POINTS@@": str(int(gameplay.get("win_points", 10000))),
        "@@BOSS_SECONDS@@": str(int(gameplay.get("boss_seconds", 150))),
        "@@BOSS_HP@@": str(int(gameplay.get("boss_hp", 1200))),
        "@@ARTIFACT_COST@@": str(int(gameplay.get("artifact_cost", 30))),
        "@@SURRENDER_AFTER@@": str(int(gameplay.get("surrender_after", 0))),
    }
    script = SINGLE_TEMPLATE
    for token, value in tokens.items():
        script = script.replace(token, value)
    if "@@" in script:
        raise ValueError("单一兵种脚本还有未替换的占位符")
    return script


if __name__ == "__main__":
    import sys
    sys.stdout.write(generate_script(json.load(sys.stdin)))
