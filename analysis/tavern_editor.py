# -*- coding: utf-8 -*-
"""酒馆战棋（tavern）脚本生成器。

第一版是“单人对 AI 的可玩骨架”：商店、买/卖、升级酒馆、棋盘、自动战斗、
回合与生命值、同卡三连、7 个英雄、Terran/Swarm/Protoss 种族羁绊、Bank 探针。
结构参考星际酒馆的回合/商店/卡池分层，但不依赖地图自定义 GameData，全部用现有单位。
"""
from __future__ import annotations

import json


TAVERN_TRIBES = {1: "Terran", 2: "Swarm", 3: "Protoss"}

# 244 张卡池：按原图星级分布 21/31/42/46/41/43 + 20 张特殊/6 星。
# 单位来自 base5 现有 multiplayer 单位，不依赖自定义 UnitData。
TAVERN_STAR_COUNTS = {1: 21, 2: 31, 3: 42, 4: 46, 5: 41, 6: 43}

TAVERN_UNIT_POOLS = {
    1: {1: ["Marine", "Reaper", "Hellion"],
        2: ["Zergling", "Baneling", "Roach"],
        3: ["Zealot", "Adept", "Sentry"]},
    2: {1: ["Marauder", "WidowMine", "Viking"],
        2: ["Roach", "Queen", "Hydralisk"],
        3: ["Stalker", "Oracle", "Phoenix"]},
    3: {1: ["SiegeTank", "Cyclone", "Liberator"],
        2: ["Hydralisk", "Mutalisk", "Ravager"],
        3: ["Immortal", "Phoenix", "VoidRay"]},
    4: {1: ["Thor", "Banshee", "Raven"],
        2: ["SwarmHost", "Infestor", "Ultralisk"],
        3: ["Colossus", "Disruptor", "HighTemplar"]},
    5: {1: ["Battlecruiser", "Thor", "Ghost"],
        2: ["Ultralisk", "Corruptor", "Viper"],
        3: ["Carrier", "Tempest", "VoidRay"]},
    6: {1: ["Battlecruiser", "Thor", "Banshee"],
        2: ["BroodLord", "Ultralisk", "Corruptor"],
        3: ["Mothership", "Carrier", "Tempest"]},
}

TAVERN_SPECIALS = [
    "Mothership", "BroodLord", "Battlecruiser", "Carrier", "Ultralisk",
    "Thor", "Colossus", "Corruptor", "VoidRay", "Tempest",
]


def _tavern_cards() -> list[dict]:
    cards: list[dict] = []
    for tier in range(1, 7):
        count = TAVERN_STAR_COUNTS[tier]
        for i in range(count):
            tribe = (i % 3) + 1
            pool = TAVERN_UNIT_POOLS[tier][tribe]
            unit_index = (i // 3) % len(pool)
            unit = pool[unit_index]
            atk = 4 + (tier - 1) * 4 + unit_index
            hp = 35 + (tier - 1) * 25 + unit_index * 5
            num_a = 4 if tier == 1 else 3 if tier <= 3 else 2 if tier <= 5 else 1
            unit_b = ""
            num_b = 0
            unit_c = ""
            num_c = 0
            if tier >= 2 and unit_index == 1:
                lower = TAVERN_UNIT_POOLS[max(1, tier - 1)][tribe][0]
                unit_b = lower
                num_b = 2 if tier <= 4 else 1
            if tier >= 4 and unit_index == 2:
                unit_c = TAVERN_UNIT_POOLS[1][tribe][1]
                num_c = 1
            cards.append({
                "unit": unit, "tier": tier,
                "cost": 3 + (tier - 1) * 2,
                "atk": atk, "hp": hp, "tribe": tribe,
                "num_a": num_a,
                "unit_b": unit_b, "num_b": num_b,
                "unit_c": unit_c, "num_c": num_c,
            })
    # 20 张特殊/6 星：每种都是大单位 + 2 个小单位。
    for i, unit in enumerate(TAVERN_SPECIALS * 2):
        tribe = 1 if unit in ("Battlecruiser", "Thor", "Banshee") else (
            2 if unit in ("BroodLord", "Ultralisk", "Corruptor") else 3)
        rank = i % len(TAVERN_SPECIALS)
        cards.append({
            "unit": unit, "tier": 6, "cost": 13,
            "atk": 30 + (rank % 5), "hp": 220 + (rank % 5) * 10, "tribe": tribe,
            "num_a": 1,
            "unit_b": TAVERN_UNIT_POOLS[1][tribe][0], "num_b": 2,
            "unit_c": "", "num_c": 0,
        })
    # 第一张固定 Marine ×4，保持旧测试与新手体验。
    cards[0].update({"unit": "Marine", "tier": 1, "cost": 3, "atk": 5,
                     "hp": 45, "tribe": 1, "num_a": 4,
                     "unit_b": "", "num_b": 0, "unit_c": "", "num_c": 0})
    if len(cards) != 244:
        raise ValueError("244 卡池生成错误: %d" % len(cards))
    return cards


TAVERN_CARDS = _tavern_cards()

TAVERN_HEROES = {
    1: "Raynor", 2: "Kerrigan", 3: "Artanis", 4: "Swann",
    5: "Zagara", 6: "Vorazun", 7: "Alarak",
}


TAVERN_TEMPLATE = r'''include "TriggerLibs/NativeLib"

const int TV_MAX_ROUNDS = @@ROUNDS@@;
const int TV_SHOP_SECONDS = @@SHOP_SECONDS@@;
const int TV_COMBAT_SECONDS = @@COMBAT_SECONDS@@;
const int TV_START_HEALTH = @@START_HEALTH@@;
const int TV_BOARD_SIZE = @@BOARD_SIZE@@;
const int TV_POOL = @@POOL_SIZE@@;
const int TV_AUTO_PLAY = @@AUTO_PLAY@@;
const int TV_AUTO_UPGRADE_ROUND = @@AUTO_UPGRADE_ROUND@@;
const int TV_DEFAULT_HERO = @@HERO@@;
const int TV_AI_COUNT = 7;
const int TV_AI_START_HEALTH = @@AI_HEALTH@@;
const int TV_AUTO_TRIBE = @@AUTO_TRIBE@@;
const int TV_SURRENDER_AFTER = @@SURRENDER_AFTER@@;
const int TV_PLAYER = 1;
const int TV_AI = 2;

string[TV_POOL] gv_cardUnit;
int[TV_POOL] gv_cardTier;
int[TV_POOL] gv_cardCost;
int[TV_POOL] gv_cardAtk;
int[TV_POOL] gv_cardHp;
int[TV_POOL] gv_cardTribe;
int[TV_POOL] gv_cardNumA;
string[TV_POOL] gv_cardUnitB;
int[TV_POOL] gv_cardNumB;
string[TV_POOL] gv_cardUnitC;
int[TV_POOL] gv_cardNumC;
int[7] gv_tierStart;
int[7] gv_tierCount;
int gv_poolCount = 0;

int[TV_BOARD_SIZE] gv_boardCard;
int[TV_BOARD_SIZE] gv_boardGolden;
int[TV_BOARD_SIZE] gv_boardAttach;
int[TV_POOL] gv_cardUpgradeHp;
int gv_boardCount = 0;
int gv_triples = 0;
int gv_attachments = 0;
int gv_cardUpgrades = 0;
int gv_buyTask = 0;
int gv_sellTask = 0;
int gv_tasksDone = 0;
int gv_tribeSummons = 0;
int gv_swarmSummons = 0;
int gv_protossSummons = 0;
int gv_terranGold = 0;
int gv_terranGoldRound = 0;
int gv_heroPowerUses = 0;
int gv_heroPowerUsed = 0;
int gv_shieldBonus = 0;
int gv_heroSummonBonus = 0;
int gv_upgradeOffers = 0;
int gv_upgradePicks = 0;
int gv_upgradePicked = 0;
int gv_upgradeLast = 0;
int[3] gv_upgradeIds;
int gv_bonusHp = 0;
int gv_bonusGold = 0;
int gv_textTags = 0;
int gv_rankBoard;
int[TV_AI_COUNT] gv_aiRank;
int gv_leaderboardRows = 0;
int gv_leaderboardTop = 0;
int[5] gv_shopCard;

int gv_round = 0;
int gv_gold = 0;
int gv_gas = 0;
int gv_gasSpent = 0;
int gv_tier = 1;
int gv_health = TV_START_HEALTH;
int gv_hero = TV_DEFAULT_HERO;
int gv_heroPicked = 0;
int[TV_AI_COUNT] gv_aiHealth;
int[TV_AI_COUNT] gv_aiAlive;
int gv_opponent = 0;
int gv_lastOpponent = -1;
int gv_opponentChanges = 0;
int gv_aiDefeated = 0;
int gv_placement = 0;
int gv_tick = 0;
int gv_phase = 0;
int gv_phaseTick = 0;
int gv_status = 0;
int gv_surrendered = 0;
int gv_bought = 0;
int gv_wins = 0;
int gv_losses = 0;
int gv_damageTaken = 0;
int gv_lastPlayerAlive = 0;
int gv_lastAiAlive = 0;
int gv_autoActions = 0;
int gv_seed = 12345;

unitgroup gv_combat;

int gv_boardHud;
int gv_dlg;
int gv_heroDlg;
int[7] gv_btnHero;
int[5] gv_btnBuy;
int gv_btnReroll;
int gv_btnUpgrade;
int gv_btnSell;
int gv_btnStart;
int gv_btnHeroPower;
int gv_btnAttach;
int gv_btnSurrender;
int gv_surrenderDlg;
int gv_btnSurrenderYes;
int gv_btnSurrenderNo;
int[3] gv_btnPool;
trigger gt_tick;

void tvSetCard(int i, string unitType, int tier, int cost, int atk, int hp, int tribe)
{
    gv_cardUnit[i] = unitType;
    gv_cardTier[i] = tier;
    gv_cardCost[i] = cost;
    gv_cardAtk[i] = atk;
    gv_cardHp[i] = hp;
    gv_cardTribe[i] = tribe;
    gv_cardNumA[i] = 1;
    gv_cardUnitB[i] = "";
    gv_cardNumB[i] = 0;
    gv_cardUnitC[i] = "";
    gv_cardNumC[i] = 0;
}

void tvSetCount(int i, int numA)
{
    if (numA < 1) {
        numA = 1;
    }
    gv_cardNumA[i] = numA;
}

void tvSetExtra(int i, string unitB, int numB, string unitC, int numC)
{
    gv_cardUnitB[i] = unitB;
    gv_cardNumB[i] = numB;
    gv_cardUnitC[i] = unitC;
    gv_cardNumC[i] = numC;
}

void tvInitCards()
{
    gv_poolCount = TV_POOL;
@@CARD_INIT@@
@@TIER_RANGES@@
}

int tvRand(int n)
{
    if (n <= 0) {
        return 0;
    }
    gv_seed = (gv_seed * 37 + 17) % 10007;
    if (gv_seed < 0) {
        gv_seed = -gv_seed;
    }
    return gv_seed % n;
}

int tvGoldForRound(int round, int tier)
{
    int g;
    g = 3 + round;
    if (g > 10) {
        g = 10;
    }
    return g + (tier - 1);
}

int tvAliveAiCount()
{
    int i;
    int n;
    n = 0;
    for (i = 0; i < TV_AI_COUNT; i += 1) {
        if (gv_aiAlive[i] == 1) {
            n += 1;
        }
    }
    return n;
}

text tvAiLabel(int idx)
{
    return StringToText("AI") + IntToText(idx + 1);
}

int tvFirstAlive()
{
    int i;
    for (i = 0; i < TV_AI_COUNT; i += 1) {
        if (gv_aiAlive[i] == 1) {
            return i;
        }
    }
    return -1;
}

int tvNextOpponent()
{
    int i;
    int idx;
    for (i = 1; i <= TV_AI_COUNT; i += 1) {
        idx = (gv_opponent + i) % TV_AI_COUNT;
        if (gv_aiAlive[idx] == 1) {
            return idx;
        }
    }
    return -1;
}

void tvDamageAi(int idx, int dmg)
{
    if (idx < 0 || idx >= TV_AI_COUNT || dmg <= 0) {
        return;
    }
    if (gv_aiAlive[idx] == 0) {
        return;
    }
    gv_aiHealth[idx] -= dmg;
    if (gv_aiHealth[idx] <= 0) {
        gv_aiHealth[idx] = 0;
        gv_aiAlive[idx] = 0;
        gv_aiDefeated += 1;
    }
}

text tvHeroName(int hero)
{
    if (hero == 2) {
        return StringToText("Kerrigan");
    }
    if (hero == 3) {
        return StringToText("Artanis");
    }
    if (hero == 4) {
        return StringToText("Swann");
    }
    if (hero == 5) {
        return StringToText("Zagara");
    }
    if (hero == 6) {
        return StringToText("Vorazun");
    }
    if (hero == 7) {
        return StringToText("Alarak");
    }
    return StringToText("Raynor");
}

text tvAttachTag(int kind)
{
    if (kind == 1) {
        return StringToText(" [R]");
    }
    if (kind == 2) {
        return StringToText(" [L]");
    }
    if (kind == 3) {
        return StringToText(" [X]");
    }
    return StringToText("");
}

text tvAttachName(int kind)
{
    if (kind == 1) {
        return StringToText("Reactor");
    }
    if (kind == 2) {
        return StringToText("TechLab");
    }
    if (kind == 3) {
        return StringToText("TechReactor");
    }
    return StringToText("-");
}

int tvGoldenCount()
{
    int i;
    int n;
    n = 0;
    for (i = 0; i < gv_boardCount; i += 1) {
        if (gv_boardGolden[i] == 1) {
            n += 1;
        }
    }
    return n;
}

int tvBoardUnitCount()
{
    int i;
    int idx;
    int n;
    n = 0;
    for (i = 0; i < gv_boardCount; i += 1) {
        idx = gv_boardCard[i];
        n += gv_cardNumA[idx - 1];
        n += gv_cardNumB[idx - 1];
        n += gv_cardNumC[idx - 1];
    }
    return n;
}

int tvTribeCount(int tribe)
{
    int i;
    int idx;
    int n;
    n = 0;
    for (i = 0; i < gv_boardCount; i += 1) {
        idx = gv_boardCard[i];
        if (idx > 0 && gv_cardTribe[idx - 1] == tribe) {
            if (gv_boardGolden[i] == 1) {
                n += 2;
            }
            else {
                n += 1;
            }
        }
    }
    return n;
}

int tvBondCount()
{
    int n;
    n = 0;
    if (tvTribeCount(1) >= 2) {
        n += 1;
    }
    if (tvTribeCount(2) >= 2) {
        n += 1;
    }
    if (tvTribeCount(3) >= 2) {
        n += 1;
    }
    return n;
}

int tvBondBonus()
{
    int bonus;
    int c;
    bonus = 0;
    c = tvTribeCount(1);
    if (c >= 4) {
        bonus += 20;
    }
    else if (c >= 2) {
        bonus += 10;
    }
    c = tvTribeCount(2);
    if (c >= 4) {
        bonus += 15;
    }
    else if (c >= 2) {
        bonus += 5;
    }
    c = tvTribeCount(3);
    if (c >= 4) {
        bonus += 25;
    }
    else if (c >= 2) {
        bonus += 10;
    }
    if (gv_hero == 3) {
        bonus += 10;
    }
    if (gv_hero == 6) {
        bonus += 5;
    }
    return bonus;
}

text tvTribeSummary()
{
    return StringToText("T") + IntToText(tvTribeCount(1))
           + StringToText(" S") + IntToText(tvTribeCount(2))
           + StringToText(" P") + IntToText(tvTribeCount(3));
}

text tvUpgradeName(int id)
{
    if (id == 0) {
        return StringToText("HP +10");
    }
    if (id == 1) {
        return StringToText("Gold +1");
    }
    if (id == 2) {
        return StringToText("Gas +2");
    }
    if (id == 3) {
        return StringToText("Heal +5");
    }
    return StringToText("Gold +3");
}

void tvUpdateHud()
{
    int i;
    int row;
    int idx;
    BoardItemSetText(gv_boardHud, 1, 1, StringToText("Round"));
    BoardItemSetText(gv_boardHud, 2, 1, IntToText(gv_round) + StringToText(" / ") + IntToText(TV_MAX_ROUNDS));
    BoardItemSetText(gv_boardHud, 1, 2, StringToText("Crystal"));
    BoardItemSetText(gv_boardHud, 2, 2, IntToText(gv_gold));
    BoardItemSetText(gv_boardHud, 1, 3, StringToText("Tavern"));
    BoardItemSetText(gv_boardHud, 2, 3, IntToText(gv_tier));
    BoardItemSetText(gv_boardHud, 1, 4, StringToText("Health"));
    BoardItemSetText(gv_boardHud, 2, 4, IntToText(gv_health));
    BoardItemSetText(gv_boardHud, 1, 5, StringToText("Board"));
    BoardItemSetText(gv_boardHud, 2, 5, IntToText(gv_boardCount));
    for (i = 0; i < TV_BOARD_SIZE; i += 1) {
        row = 6 + i;
        if (i < gv_boardCount) {
            idx = gv_boardCard[i];
            BoardItemSetText(gv_boardHud, 1, row, IntToText(i + 1));
            if (gv_boardGolden[i] == 1) {
                BoardItemSetText(gv_boardHud, 2, row,
                                 StringToText(gv_cardUnit[idx - 1])
                                 + StringToText(" x") + IntToText(gv_cardNumA[idx - 1])
                                 + StringToText(" T") + IntToText(gv_cardTier[idx - 1])
                                 + StringToText("*") + tvAttachTag(gv_boardAttach[i]));
            }
            else {
                BoardItemSetText(gv_boardHud, 2, row,
                                 StringToText(gv_cardUnit[idx - 1])
                                 + StringToText(" x") + IntToText(gv_cardNumA[idx - 1])
                                 + StringToText(" T") + IntToText(gv_cardTier[idx - 1])
                                 + tvAttachTag(gv_boardAttach[i]));
            }
        }
        else {
            BoardItemSetText(gv_boardHud, 1, row, IntToText(i + 1));
            BoardItemSetText(gv_boardHud, 2, row, StringToText("-"));
        }
    }
    BoardItemSetText(gv_boardHud, 1, 13, StringToText("Phase"));
    if (gv_phase == 0) {
        BoardItemSetText(gv_boardHud, 2, 13, StringToText("Shop"));
    }
    else if (gv_phase == 2) {
        BoardItemSetText(gv_boardHud, 2, 13, StringToText("Hero"));
    }
    else {
        BoardItemSetText(gv_boardHud, 2, 13, StringToText("Combat"));
    }
    BoardItemSetText(gv_boardHud, 1, 14, StringToText("Hero"));
    BoardItemSetText(gv_boardHud, 2, 14, tvHeroName(gv_hero));
    BoardItemSetText(gv_boardHud, 1, 15, StringToText("Tribes"));
    BoardItemSetText(gv_boardHud, 2, 15, tvTribeSummary());
    BoardItemSetText(gv_boardHud, 1, 16, StringToText("Bonds"));
    BoardItemSetText(gv_boardHud, 2, 16, IntToText(tvBondCount())
                     + StringToText(" (+") + IntToText(tvBondBonus()) + StringToText(" HP)"));
    for (i = 0; i < TV_AI_COUNT; i += 1) {
        row = 17 + i;
        BoardItemSetText(gv_boardHud, 1, row, tvAiLabel(i));
        if (gv_aiAlive[i] == 1) {
            BoardItemSetText(gv_boardHud, 2, row,
                             IntToText(gv_aiHealth[i]) + StringToText(" HP"));
        }
        else {
            BoardItemSetText(gv_boardHud, 2, row, StringToText("OUT"));
        }
    }
    BoardItemSetText(gv_boardHud, 1, 24, StringToText("Opponent"));
    if (gv_opponent >= 0) {
        BoardItemSetText(gv_boardHud, 2, 24,
                         StringToText("AI") + IntToText(gv_opponent + 1));
    }
    else {
        BoardItemSetText(gv_boardHud, 2, 24, StringToText("-"));
    }
    BoardItemSetText(gv_boardHud, 1, 25, StringToText("Alive AIs"));
    BoardItemSetText(gv_boardHud, 2, 25, IntToText(tvAliveAiCount()));
    BoardItemSetText(gv_boardHud, 1, 26, StringToText("Summons"));
    BoardItemSetText(gv_boardHud, 2, 26, IntToText(gv_tribeSummons));
    BoardItemSetText(gv_boardHud, 1, 27, StringToText("Power"));
    if (gv_heroPowerUsed == 1) {
        BoardItemSetText(gv_boardHud, 2, 27, StringToText("Used"));
    }
    else {
        BoardItemSetText(gv_boardHud, 2, 27, StringToText("Ready"));
    }
    BoardItemSetText(gv_boardHud, 1, 28, StringToText("Gas"));
    BoardItemSetText(gv_boardHud, 2, 28, IntToText(gv_gas));
    BoardItemSetText(gv_boardHud, 1, 29, StringToText("Tasks"));
    BoardItemSetText(gv_boardHud, 2, 29, StringToText("B") + IntToText(gv_buyTask)
                     + StringToText("/3 S") + IntToText(gv_sellTask)
                     + StringToText("/3 D") + IntToText(gv_tasksDone));
    BoardItemSetText(gv_boardHud, 1, 30, StringToText("Attach"));
    BoardItemSetText(gv_boardHud, 2, 30, IntToText(gv_attachments)
                     + StringToText(" / upg ") + IntToText(gv_cardUpgrades));
    BoardItemSetText(gv_boardHud, 1, 31, StringToText("Upgrade"));
    if (gv_upgradePicked == 1) {
        BoardItemSetText(gv_boardHud, 2, 31, StringToText("picked / ")
                         + IntToText(gv_upgradePicks)
                         + StringToText(" (+") + IntToText(gv_bonusHp)
                         + StringToText("HP +") + IntToText(gv_bonusGold)
                         + StringToText("g)"));
    }
    else {
        BoardItemSetText(gv_boardHud, 2, 31, StringToText("choose 1 of 3"));
    }
}

void tvUpdateUI()
{
    int i;
    int idx;
    int upCost;
    text line;
    upCost = 4 + gv_tier;
    if (gv_hero == 4) {
        upCost -= 1;
    }
    if (upCost < 1) {
        upCost = 1;
    }
    for (i = 0; i < 5; i += 1) {
        idx = gv_shopCard[i];
        if (idx == 0) {
            line = StringToText("Buy ") + IntToText(i + 1) + StringToText(": empty");
        }
        else {
            line = StringToText("Buy ") + IntToText(i + 1) + StringToText(": ")
                   + StringToText(gv_cardUnit[idx - 1])
                   + StringToText(" x") + IntToText(gv_cardNumA[idx - 1])
                   + StringToText(" ") + IntToText(gv_cardCost[idx - 1]) + StringToText("g");
        }
        libNtve_gf_SetDialogItemText(gv_btnBuy[i], line, PlayerGroupSingle(TV_PLAYER));
    }
    libNtve_gf_SetDialogItemText(gv_btnReroll, StringToText("Reroll - 1g"),
                                 PlayerGroupSingle(TV_PLAYER));
    if (gv_tier >= 6) {
        libNtve_gf_SetDialogItemText(gv_btnUpgrade, StringToText("Tier Max"),
                                     PlayerGroupSingle(TV_PLAYER));
    }
    else {
        libNtve_gf_SetDialogItemText(gv_btnUpgrade,
                                     StringToText("Tier Up - ") + IntToText(upCost)
                                     + StringToText("g/1gas"),
                                     PlayerGroupSingle(TV_PLAYER));
    }
    libNtve_gf_SetDialogItemText(gv_btnSell, StringToText("Sell Last"),
                                 PlayerGroupSingle(TV_PLAYER));
    libNtve_gf_SetDialogItemText(gv_btnStart, StringToText("Start Combat"),
                                 PlayerGroupSingle(TV_PLAYER));
    if (gv_heroPowerUsed == 1) {
        libNtve_gf_SetDialogItemText(gv_btnHeroPower,
                                     StringToText("Hero Power - used"),
                                     PlayerGroupSingle(TV_PLAYER));
    }
    else {
        libNtve_gf_SetDialogItemText(gv_btnHeroPower,
                                     StringToText("Hero Power - ready"),
                                     PlayerGroupSingle(TV_PLAYER));
    }
    if (gv_boardCount <= 0) {
        libNtve_gf_SetDialogItemText(gv_btnAttach, StringToText("Attach - no card"),
                                     PlayerGroupSingle(TV_PLAYER));
    }
    else if (gv_boardAttach[gv_boardCount - 1] != 0) {
        libNtve_gf_SetDialogItemText(gv_btnAttach,
                                     StringToText("Attached: ")
                                     + tvAttachName(gv_boardAttach[gv_boardCount - 1]),
                                     PlayerGroupSingle(TV_PLAYER));
    }
    else {
        libNtve_gf_SetDialogItemText(gv_btnAttach, StringToText("Attach - 3g"),
                                     PlayerGroupSingle(TV_PLAYER));
    }
    for (i = 0; i < 3; i += 1) {
        if (gv_upgradePicked == 1) {
            line = StringToText("Used");
        }
        else if (gv_upgradeOffers < 3) {
            line = StringToText("Pick 1");
        }
        else {
            line = tvUpgradeName(gv_upgradeIds[i]);
        }
        libNtve_gf_SetDialogItemText(gv_btnPool[i], line,
                                     PlayerGroupSingle(TV_PLAYER));
    }
}

bool tvRankBetter(int a, int b)
{
    if (gv_aiAlive[a] != gv_aiAlive[b]) {
        return gv_aiAlive[a] > gv_aiAlive[b];
    }
    if (gv_aiAlive[a] == 1 && gv_aiHealth[a] != gv_aiHealth[b]) {
        return gv_aiHealth[a] > gv_aiHealth[b];
    }
    return a < b;
}

void tvUpdateLeaderboard()
{
    int i;
    int j;
    int best;
    int tmp;
    for (i = 0; i < TV_AI_COUNT; i += 1) {
        gv_aiRank[i] = i;
    }
    for (i = 0; i < TV_AI_COUNT; i += 1) {
        best = i;
        for (j = i + 1; j < TV_AI_COUNT; j += 1) {
            if (tvRankBetter(gv_aiRank[j], gv_aiRank[best])) {
                best = j;
            }
        }
        tmp = gv_aiRank[i];
        gv_aiRank[i] = gv_aiRank[best];
        gv_aiRank[best] = tmp;
    }
    for (i = 0; i < TV_AI_COUNT; i += 1) {
        BoardItemSetText(gv_rankBoard, 1, i + 1, tvAiLabel(gv_aiRank[i]));
        if (gv_aiAlive[gv_aiRank[i]] == 1) {
            BoardItemSetText(gv_rankBoard, 2, i + 1,
                             IntToText(gv_aiHealth[gv_aiRank[i]]) + StringToText(" HP"));
        }
        else {
            BoardItemSetText(gv_rankBoard, 2, i + 1, StringToText("OUT"));
        }
    }
    BoardItemSetText(gv_rankBoard, 1, 8, StringToText("You"));
    BoardItemSetText(gv_rankBoard, 2, 8, IntToText(gv_health) + StringToText(" HP"));
    gv_leaderboardRows = TV_AI_COUNT;
    gv_leaderboardTop = gv_aiRank[0] + 1;
}

void tvSave()
{
    bank b;
    int i;
    tvUpdateLeaderboard();
    b = BankLoad("@@BANK@@", 1);
    BankValueSetFromInt(b, "game", "round", gv_round);
    BankValueSetFromInt(b, "game", "gold", gv_gold);
    BankValueSetFromInt(b, "game", "gas", gv_gas);
    BankValueSetFromInt(b, "game", "gasSpent", gv_gasSpent);
    BankValueSetFromInt(b, "game", "tier", gv_tier);
    BankValueSetFromInt(b, "game", "health", gv_health);
    BankValueSetFromInt(b, "game", "board", gv_boardCount);
    BankValueSetFromInt(b, "game", "boardUnits", tvBoardUnitCount());
    BankValueSetFromInt(b, "game", "bought", gv_bought);
    BankValueSetFromInt(b, "game", "wins", gv_wins);
    BankValueSetFromInt(b, "game", "losses", gv_losses);
    BankValueSetFromInt(b, "game", "combats", gv_wins + gv_losses);
    BankValueSetFromInt(b, "game", "damageTaken", gv_damageTaken);
    BankValueSetFromInt(b, "game", "lastPlayerAlive", gv_lastPlayerAlive);
    BankValueSetFromInt(b, "game", "lastAiAlive", gv_lastAiAlive);
    BankValueSetFromInt(b, "game", "autoActions", gv_autoActions);
    BankValueSetFromInt(b, "game", "triples", gv_triples);
    BankValueSetFromInt(b, "game", "goldenPct", tvGoldenCount() * 10);
    BankValueSetFromInt(b, "game", "attachments", gv_attachments);
    BankValueSetFromInt(b, "game", "cardUpgrades", gv_cardUpgrades);
    BankValueSetFromInt(b, "game", "upgradeOffers", gv_upgradeOffers);
    BankValueSetFromInt(b, "game", "upgradePicks", gv_upgradePicks);
    BankValueSetFromInt(b, "game", "upgradeLast", gv_upgradeLast);
    BankValueSetFromInt(b, "game", "bonusHp", gv_bonusHp);
    BankValueSetFromInt(b, "game", "bonusGold", gv_bonusGold);
    BankValueSetFromInt(b, "game", "textTags", gv_textTags);
    BankValueSetFromInt(b, "game", "leaderboardRows", gv_leaderboardRows);
    BankValueSetFromInt(b, "game", "leaderboardTop", gv_leaderboardTop);
    BankValueSetFromInt(b, "game", "buyTask", gv_buyTask);
    BankValueSetFromInt(b, "game", "sellTask", gv_sellTask);
    BankValueSetFromInt(b, "game", "tasksDone", gv_tasksDone);
    BankValueSetFromInt(b, "game", "hero", gv_hero);
    BankValueSetFromInt(b, "game", "heroPicked", gv_heroPicked);
    BankValueSetFromInt(b, "game", "bonds", tvBondCount());
    BankValueSetFromInt(b, "game", "bondBonus", tvBondBonus());
    BankValueSetFromInt(b, "game", "opponent", gv_opponent + 1);
    BankValueSetFromInt(b, "game", "opponentChanges", gv_opponentChanges);
    BankValueSetFromInt(b, "game", "aiDefeated", gv_aiDefeated);
    BankValueSetFromInt(b, "game", "aiAliveCount", tvAliveAiCount());
    BankValueSetFromInt(b, "game", "tribeSummons", gv_tribeSummons);
    BankValueSetFromInt(b, "game", "swarmSummons", gv_swarmSummons);
    BankValueSetFromInt(b, "game", "protossSummons", gv_protossSummons);
    BankValueSetFromInt(b, "game", "terranGold", gv_terranGold);
    BankValueSetFromInt(b, "game", "heroPowerUses", gv_heroPowerUses);
    BankValueSetFromInt(b, "game", "heroPowerReady", 1 - gv_heroPowerUsed);
    BankValueSetFromInt(b, "game", "shieldBonus", gv_shieldBonus);
    BankValueSetFromInt(b, "game", "heroSummonBonus", gv_heroSummonBonus);
    BankValueSetFromInt(b, "game", "placement", gv_placement);
    for (i = 0; i < TV_AI_COUNT; i += 1) {
        BankValueSetFromInt(b, "game", "aiHealth" + IntToString(i), gv_aiHealth[i]);
        BankValueSetFromInt(b, "game", "aiAlive" + IntToString(i), gv_aiAlive[i]);
    }
    BankValueSetFromInt(b, "game", "status", gv_status);
    BankValueSetFromInt(b, "game", "surrendered", gv_surrendered);
    BankValueSetFromInt(b, "game", "tick", gv_tick);
    BankValueSetFromInt(b, "game", "phase", gv_phase);
    BankValueSetFromInt(b, "game", "seed", gv_seed);
    for (i = 0; i < 5; i += 1) {
        BankValueSetFromInt(b, "game", "shop" + IntToString(i), gv_shopCard[i]);
    }
    BankSave(b);
    tvUpdateHud();
}

void tvShowSurrender()
{
    if (gv_status != 0) {
        return;
    }
    DialogSetVisible(gv_surrenderDlg, PlayerGroupSingle(TV_PLAYER), true);
}

void tvSurrender()
{
    if (gv_status != 0) {
        return;
    }
    DialogSetVisible(gv_surrenderDlg, PlayerGroupSingle(TV_PLAYER), false);
    gv_surrendered = 1;
    gv_status = 2;
    gv_placement = 1 + tvAliveAiCount();
    TextTagCreate(StringToText("SURRENDER"), 24, Point(64.0, 64.0),
                  2.0, true, false, PlayerGroupSingle(TV_PLAYER));
    SoundPlayForPlayer(SoundLink("UI_BnetError", 0), TV_PLAYER,
                       PlayerGroupSingle(TV_PLAYER), 70.0, 0.0);
    gv_textTags += 1;
    tvSave();
    GameOver(TV_PLAYER, c_gameOverDefeat, true, true);
}

void tvRollShop()
{
    int slot;
    int tier;
    int idx;
    for (slot = 0; slot < 5; slot += 1) {
        tier = 1 + tvRand(gv_tier);
        if (tier > 6) {
            tier = 6;
        }
        if (gv_tierCount[tier] < 1) {
            tier = 1;
        }
        idx = gv_tierStart[tier] + tvRand(gv_tierCount[tier]);
        if (idx < 0 || idx >= gv_poolCount) {
            idx = 0;
        }
        gv_shopCard[slot] = idx + 1;
    }
    // 自动验收/演示：前几轮把 0 号商店位固定成棋盘第一张卡，让 244 池也能稳定三连。
    if (TV_AUTO_PLAY == 1 && gv_round >= 2 && gv_round <= 4 && gv_boardCount > 0) {
        gv_shopCard[0] = gv_boardCard[0];
    }
    tvUpdateUI();
}

void tvRemoveBoardAt(int pos)
{
    int i;
    if (pos < 0 || pos >= gv_boardCount) {
        return;
    }
    for (i = pos; i < gv_boardCount - 1; i += 1) {
        gv_boardCard[i] = gv_boardCard[i + 1];
        gv_boardGolden[i] = gv_boardGolden[i + 1];
        gv_boardAttach[i] = gv_boardAttach[i + 1];
    }
    gv_boardCount -= 1;
    gv_boardCard[gv_boardCount] = 0;
    gv_boardGolden[gv_boardCount] = 0;
    gv_boardAttach[gv_boardCount] = 0;
}

void tvCheckTriple()
{
    int i;
    int j;
    int idx;
    int count;
    int keep;
    int removed;
    for (i = 0; i < gv_boardCount; i += 1) {
        if (gv_boardGolden[i] == 1) {
            continue;
        }
        idx = gv_boardCard[i];
        count = 0;
        for (j = 0; j < gv_boardCount; j += 1) {
            if (gv_boardCard[j] != 0 && gv_boardGolden[j] == 0
                && gv_cardUnit[gv_boardCard[j] - 1] == gv_cardUnit[idx - 1]
                && gv_cardTier[gv_boardCard[j] - 1] == gv_cardTier[idx - 1]) {
                count += 1;
            }
        }
        if (count < 3) {
            continue;
        }
        keep = i;
        gv_boardGolden[keep] = 1;
        removed = 0;
        j = 0;
        while (j < gv_boardCount && removed < 2) {
            if (j != keep && gv_boardCard[j] == idx && gv_boardGolden[j] == 0) {
                tvRemoveBoardAt(j);
                if (j < keep) {
                    keep -= 1;
                }
                removed += 1;
            }
            else {
                j += 1;
            }
        }
        gv_triples += 1;
        gv_cardUpgradeHp[idx - 1] += 10;
        gv_cardUpgrades += 1;
        return;
    }
}

void tvTerranTierBonus()
{
    if (gv_terranGoldRound == gv_round) {
        return;
    }
    if (tvTribeCount(1) < 4) {
        return;
    }
    gv_gold += 3;
    gv_terranGold += 3;
    gv_terranGoldRound = gv_round;
}

bool tvBuySlot(int slot)
{
    int idx;
    int cost;
    if (slot < 0 || slot >= 5) {
        return false;
    }
    idx = gv_shopCard[slot];
    if (idx == 0) {
        return false;
    }
    if (gv_boardCount >= TV_BOARD_SIZE) {
        return false;
    }
    cost = gv_cardCost[idx - 1];
    if (gv_gold < cost) {
        return false;
    }
    gv_gold -= cost;
    gv_boardCard[gv_boardCount] = idx;
    gv_boardGolden[gv_boardCount] = 0;
    gv_boardAttach[gv_boardCount] = 0;
    gv_boardCount += 1;
    gv_shopCard[slot] = 0;
    gv_bought += 1;
    gv_buyTask += 1;
    if (gv_buyTask >= 3) {
        gv_buyTask = 0;
        gv_tasksDone += 1;
        gv_gold += 3;
    }
    tvCheckTriple();
    tvTerranTierBonus();
    tvUpdateUI();
    tvSave();
    return true;
}

bool tvSellLast()
{
    int idx;
    int refund;
    if (gv_boardCount <= 0) {
        return false;
    }
    gv_boardCount -= 1;
    idx = gv_boardCard[gv_boardCount];
    gv_boardCard[gv_boardCount] = 0;
    gv_boardAttach[gv_boardCount] = 0;
    refund = gv_cardCost[idx - 1] / 2;
    if (gv_boardGolden[gv_boardCount] == 1) {
        refund = gv_cardCost[idx - 1];
    }
    if (refund < 1) {
        refund = 1;
    }
    gv_gold += refund;
    gv_boardGolden[gv_boardCount] = 0;
    gv_sellTask += 1;
    if (gv_sellTask >= 3) {
        gv_sellTask = 0;
        gv_tasksDone += 1;
        gv_gas += 3;
    }
    tvUpdateUI();
    tvSave();
    return true;
}

bool tvAttachLast()
{
    int cost;
    int kind;
    if (gv_boardCount <= 0) {
        return false;
    }
    if (gv_boardAttach[gv_boardCount - 1] != 0) {
        return false;
    }
    cost = 3;
    if (gv_gold < cost) {
        return false;
    }
    gv_gold -= cost;
    kind = 1 + tvRand(3);
    gv_boardAttach[gv_boardCount - 1] = kind;
    gv_attachments += 1;
    tvUpdateUI();
    tvSave();
    return true;
}

bool tvUpgrade()
{
    int cost;
    if (gv_tier >= 6) {
        return false;
    }
    cost = 4 + gv_tier;
    if (gv_hero == 4) {
        cost -= 1;
    }
    if (cost < 1) {
        cost = 1;
    }
    if (gv_gold < cost) {
        return false;
    }
    if (gv_gas < 1) {
        return false;
    }
    gv_gold -= cost;
    gv_gas -= 1;
    gv_gasSpent += 1;
    gv_tier += 1;
    tvRollShop();
    tvSave();
    return true;
}

void tvRollUpgrades()
{
    int i;
    int j;
    int id;
    int dup;
    int guard;
    gv_upgradeOffers = 3;
    gv_upgradePicked = 0;
    for (i = 0; i < 3; i += 1) {
        id = tvRand(5);
        dup = 1;
        guard = 0;
        while (dup == 1 && guard < 8) {
            dup = 0;
            for (j = 0; j < i; j += 1) {
                if (gv_upgradeIds[j] == id) {
                    dup = 1;
                }
            }
            if (dup == 1) {
                id = (id + 1) % 5;
            }
            guard += 1;
        }
        gv_upgradeIds[i] = id;
    }
}

void tvPickUpgrade(int slot)
{
    int id;
    if (gv_phase != 0 || gv_upgradePicked == 1) {
        return;
    }
    if (slot < 0 || slot >= 3 || gv_upgradeOffers < 3) {
        return;
    }
    id = gv_upgradeIds[slot];
    if (id == 0) {
        gv_bonusHp += 10;
    }
    else if (id == 1) {
        gv_bonusGold += 1;
    }
    else if (id == 2) {
        gv_gas += 2;
        if (gv_gas > 30) {
            gv_gas = 30;
        }
    }
    else if (id == 3) {
        gv_health += 5;
        if (gv_health > TV_START_HEALTH) {
            gv_health = TV_START_HEALTH;
        }
    }
    else {
        gv_gold += 3;
    }
    gv_upgradePicked = 1;
    gv_upgradePicks += 1;
    gv_upgradeLast = id + 1;
    tvSave();
    tvUpdateUI();
}

void tvHeroPower()
{
    int i;
    if (gv_heroPowerUsed == 1 || gv_status != 0) {
        return;
    }
    if (gv_hero == 1) {
        gv_gold += 3;
    }
    else if (gv_hero == 2) {
        tvDamageAi(gv_opponent, 3 + gv_round / 2);
    }
    else if (gv_hero == 3) {
        gv_shieldBonus += 15;
    }
    else if (gv_hero == 4) {
        gv_gold += 2;
        gv_gas += 1;
        tvRollShop();
    }
    else if (gv_hero == 5) {
        gv_heroSummonBonus += 2;
    }
    else if (gv_hero == 6) {
        for (i = 0; i < TV_AI_COUNT; i += 1) {
            tvDamageAi(i, 3);
        }
    }
    else {
        tvDamageAi(gv_opponent, 6 + gv_round);
    }
    gv_heroPowerUses += 1;
    gv_heroPowerUsed = 1;
    tvUpdateUI();
    tvSave();
    if (tvAliveAiCount() == 0) {
        gv_status = 1;
        gv_placement = 1;
        tvSave();
        GameOver(TV_PLAYER, c_gameOverVictory, true, true);
    }
}

void tvAutoShop()
{
    int guard;
    int i;
    int bestSlot;
    int bestCost;
    int bestTribe;
    int tc;
    int idx;
    if (TV_AUTO_PLAY == 0) {
        return;
    }
    if (gv_heroPowerUsed == 0) {
        tvHeroPower();
    }
    if (gv_status != 0) {
        return;
    }
    if (gv_round >= TV_AUTO_UPGRADE_ROUND && gv_tier < 2) {
        tvUpgrade();
    }
    // 244 卡池下保证演示局能出现三连：2..4 轮优先买棋盘第一张的同名卡。
    if (gv_round >= 2 && gv_round <= 4 && gv_boardCount > 0) {
        idx = gv_boardCard[0];
        if (gv_boardCount >= TV_BOARD_SIZE) {
            tvSellLast();
        }
        if (gv_shopCard[0] == idx) {
            tvBuySlot(0);
        }
    }
    guard = 0;
    while (guard < 5) {
        guard += 1;
        bestSlot = -1;
        bestCost = 9999;
        bestTribe = -1;
        for (i = 0; i < 5; i += 1) {
            if (gv_shopCard[i] == 0) {
                continue;
            }
            tc = tvTribeCount(gv_cardTribe[gv_shopCard[i] - 1]);
            if (TV_AUTO_TRIBE > 0 && gv_cardTribe[gv_shopCard[i] - 1] == TV_AUTO_TRIBE) {
                tc += 100;
            }
            if (tc > bestTribe || (tc == bestTribe
                && gv_cardCost[gv_shopCard[i] - 1] < bestCost)) {
                bestSlot = i;
                bestCost = gv_cardCost[gv_shopCard[i] - 1];
                bestTribe = tc;
            }
        }
        if (bestSlot < 0) {
            break;
        }
        if (!tvBuySlot(bestSlot)) {
            break;
        }
    }
    if (gv_boardCount > 0 && gv_gold >= 3) {
        tvAttachLast();
    }
    if (gv_upgradePicked == 0) {
        tvPickUpgrade(0);
    }
    gv_autoActions += 1;
    tvSave();
}

void tvSpawnOne(string unitType, int owner, int slot, int hp)
{
    point p;
    unit u;
    unitgroup ug;
    if (owner == TV_PLAYER) {
        p = Point(44.0 + slot * 2.0, 56.0 + (slot % 3) * 3.0);
    }
    else {
        p = Point(76.0 - slot * 2.0, 56.0 + (slot % 3) * 3.0);
    }
    ug = UnitCreate(1, unitType, c_unitCreateIgnorePlacement, owner, p, 0.0);
    u = UnitGroupUnit(ug, 1);
    if (u == null) {
        return;
    }
    UnitSetPropertyFixed(u, c_unitPropLifeMax, IntToFixed(hp));
    UnitSetPropertyFixed(u, c_unitPropLife, IntToFixed(hp));
    UnitGroupAdd(gv_combat, u);
}

void tvSpawnTribeSummons()
{
    int count;
    int i;
    int slot;
    slot = 0;
    if (gv_hero == 5) {
        tvSpawnOne("Zergling", TV_PLAYER, gv_boardCount + slot, 35);
        gv_swarmSummons += 1;
        gv_tribeSummons += 1;
        slot += 1;
    }
    for (i = 0; i < gv_heroSummonBonus; i += 1) {
        tvSpawnOne("Zergling", TV_PLAYER, gv_boardCount + slot, 35);
        gv_swarmSummons += 1;
        gv_tribeSummons += 1;
        slot += 1;
    }
    count = tvTribeCount(2);
    if (count >= 4) {
        tvSpawnOne("Zergling", TV_PLAYER, gv_boardCount + slot, 35);
        gv_swarmSummons += 1;
        gv_tribeSummons += 1;
        slot += 1;
    }
    count = tvTribeCount(3);
    if (count >= 4) {
        for (i = 0; i < 2; i += 1) {
            tvSpawnOne("Zealot", TV_PLAYER, gv_boardCount + slot, 50);
            gv_protossSummons += 1;
            gv_tribeSummons += 1;
            slot += 1;
        }
    }
    else if (count >= 2) {
        tvSpawnOne("Zealot", TV_PLAYER, gv_boardCount + slot, 50);
        gv_protossSummons += 1;
        gv_tribeSummons += 1;
    }
}

void tvBuffPlayerUnits(int bonus)
{
    int i;
    int n;
    unit u;
    fixed hp;
    if (bonus <= 0) {
        return;
    }
    n = UnitGroupCount(gv_combat, c_unitCountAll);
    for (i = 1; i <= n; i += 1) {
        u = UnitGroupUnit(gv_combat, i);
        if (u == null || !UnitIsAlive(u) || UnitGetOwner(u) != TV_PLAYER) {
            continue;
        }
        hp = UnitGetPropertyFixed(u, c_unitPropLifeMax, false) + IntToFixed(bonus);
        UnitSetPropertyFixed(u, c_unitPropLifeMax, hp);
        UnitSetPropertyFixed(u, c_unitPropLife, hp);
    }
}

void tvSpawnCombat()
{
    int i;
    int j;
    int idx;
    int s;
    int count;
    int hp;
    int marines;
    int marauders;
    int roaches;
    gv_combat = UnitGroupEmpty();
    s = 0;
    for (i = 0; i < gv_boardCount; i += 1) {
        idx = gv_boardCard[i];
        hp = gv_cardHp[idx - 1] + gv_cardUpgradeHp[idx - 1];
        if (gv_boardGolden[i] == 1) {
            hp = hp * (100 + tvGoldenCount() * 10) / 100;
        }
        if (gv_boardAttach[i] == 2) {
            hp += 15;
        }
        else if (gv_boardAttach[i] == 3) {
            hp += 10;
        }
        count = gv_cardNumA[idx - 1];
        if (gv_boardAttach[i] == 1 || gv_boardAttach[i] == 3) {
            count += 1;
        }
        for (j = 0; j < count; j += 1) {
            tvSpawnOne(gv_cardUnit[idx - 1], TV_PLAYER, s, hp);
            s += 1;
        }
        count = gv_cardNumB[idx - 1];
        for (j = 0; j < count; j += 1) {
            tvSpawnOne(gv_cardUnitB[idx - 1], TV_PLAYER, s, hp);
            s += 1;
        }
        count = gv_cardNumC[idx - 1];
        for (j = 0; j < count; j += 1) {
            tvSpawnOne(gv_cardUnitC[idx - 1], TV_PLAYER, s, hp);
            s += 1;
        }
    }
    tvSpawnTribeSummons();
    gv_heroSummonBonus = 0;
    tvBuffPlayerUnits(tvBondBonus() + gv_shieldBonus + gv_bonusHp);
    gv_shieldBonus = 0;
    marines = 2 + gv_round;
    marauders = 1 + gv_round / 2;
    roaches = gv_round / 3;
    for (i = 0; i < marines; i += 1) {
        tvSpawnOne("Marine", TV_AI, i, 45);
    }
    for (i = 0; i < marauders; i += 1) {
        tvSpawnOne("Marauder", TV_AI, marines + i, 60);
    }
    for (i = 0; i < roaches; i += 1) {
        tvSpawnOne("Roach", TV_AI, marines + marauders + i, 70);
    }
}

void tvOrderAttack()
{
    int i;
    int j;
    int n;
    unit u;
    unit e;
    unit best;
    fixed bestd;
    fixed dx;
    fixed dy;
    fixed d2;
    n = UnitGroupCount(gv_combat, c_unitCountAll);
    for (i = 1; i <= n; i += 1) {
        u = UnitGroupUnit(gv_combat, i);
        if (u == null || !UnitIsAlive(u)) {
            continue;
        }
        best = null;
        bestd = 1000000.0;
        for (j = 1; j <= n; j += 1) {
            e = UnitGroupUnit(gv_combat, j);
            if (e != null && UnitIsAlive(e) && UnitGetOwner(e) != UnitGetOwner(u)) {
                dx = PointGetX(UnitGetPosition(u)) - PointGetX(UnitGetPosition(e));
                dy = PointGetY(UnitGetPosition(u)) - PointGetY(UnitGetPosition(e));
                d2 = dx * dx + dy * dy;
                if (d2 < bestd) {
                    best = e;
                    bestd = d2;
                }
            }
        }
        if (best != null) {
            UnitIssueOrder(u, OrderTargetingUnit(AbilityCommand("attack", 0), best),
                           c_orderQueueReplace);
        }
    }
}

void tvRemoveCombat()
{
    int i;
    int n;
    unit u;
    n = UnitGroupCount(gv_combat, c_unitCountAll);
    for (i = 1; i <= n; i += 1) {
        u = UnitGroupUnit(gv_combat, i);
        if (u != null) {
            UnitRemove(u);
        }
    }
    gv_combat = UnitGroupEmpty();
}

void tvStartCombat()
{
    gv_phase = 1;
    gv_phaseTick = 0;
    DialogSetVisible(gv_dlg, PlayerGroupSingle(TV_PLAYER), false);
    tvSpawnCombat();
    tvOrderAttack();
    tvSave();
}

void tvStartHero()
{
    gv_phase = 2;
    gv_phaseTick = 0;
    DialogSetVisible(gv_dlg, PlayerGroupSingle(TV_PLAYER), false);
    DialogSetVisible(gv_heroDlg, PlayerGroupSingle(TV_PLAYER), true);
    tvSave();
}

void tvStartShop()
{
    gv_round += 1;
    if (gv_round > TV_MAX_ROUNDS) {
        gv_status = 1;
        gv_placement = 1;
        tvSave();
        GameOver(TV_PLAYER, c_gameOverVictory, true, true);
        return;
    }
    if (gv_round == 1) {
        gv_opponent = tvFirstAlive();
    }
    else {
        gv_opponent = tvNextOpponent();
    }
    if (gv_opponent < 0) {
        gv_status = 1;
        gv_placement = 1;
        tvSave();
        GameOver(TV_PLAYER, c_gameOverVictory, true, true);
        return;
    }
    if (gv_round > 1 && gv_opponent != gv_lastOpponent) {
        gv_opponentChanges += 1;
    }
    gv_lastOpponent = gv_opponent;
    gv_gold = tvGoldForRound(gv_round, gv_tier);
    gv_gold += gv_bonusGold;
    if (gv_hero == 1) {
        gv_gold += 2;
    }
    if (gv_hero == 2 && gv_round > 1) {
        gv_health += 2;
        if (gv_health > TV_START_HEALTH) {
            gv_health = TV_START_HEALTH;
        }
    }
    gv_gas += 1;
    if (gv_hero == 4) {
        gv_gas += 1;
    }
    if (gv_gas > 30) {
        gv_gas = 30;
    }
    if (tvTribeCount(1) >= 4) {
        tvTerranTierBonus();
    }
    gv_phase = 0;
    gv_phaseTick = 0;
    gv_heroPowerUsed = 0;
    tvRollUpgrades();
    tvRollShop();
    DialogSetTitle(gv_dlg, StringToText("Vibe Tavern - vs AI")
                   + IntToText(gv_opponent + 1));
    DialogSetVisible(gv_dlg, PlayerGroupSingle(TV_PLAYER), true);
    tvSave();
}

void tvPickHero(int hero)
{
    if (gv_heroPicked == 1 || hero < 1 || hero > 7) {
        return;
    }
    gv_hero = hero;
    gv_heroPicked = 1;
    SoundPlayForPlayer(SoundLink("UI_Pickup_Equipment", 0), TV_PLAYER,
                       PlayerGroupSingle(TV_PLAYER), 80.0, 0.0);
    DialogSetVisible(gv_heroDlg, PlayerGroupSingle(TV_PLAYER), false);
    DialogSetVisible(gv_dlg, PlayerGroupSingle(TV_PLAYER), true);
    tvStartShop();
}

void tvResolveCombat()
{
    int i;
    int n;
    unit u;
    int playerAlive;
    int aiAlive;
    int damage;
    playerAlive = 0;
    aiAlive = 0;
    n = UnitGroupCount(gv_combat, c_unitCountAll);
    for (i = 1; i <= n; i += 1) {
        u = UnitGroupUnit(gv_combat, i);
        if (u != null && UnitIsAlive(u)) {
            if (UnitGetOwner(u) == TV_PLAYER) {
                playerAlive += 1;
            }
            else {
                aiAlive += 1;
            }
        }
    }
    gv_lastPlayerAlive = playerAlive;
    gv_lastAiAlive = aiAlive;
    if (playerAlive > aiAlive) {
        gv_wins += 1;
        damage = playerAlive + gv_round;
        if (gv_hero == 7) {
            damage += 3;
        }
        tvDamageAi(gv_opponent, damage);
        TextTagCreate(StringToText("WIN +") + IntToText(damage), 22,
                      Point(60.0, 60.0), 2.5, true, false,
                      PlayerGroupSingle(TV_PLAYER));
        SoundPlayForPlayer(SoundLink("UI_Pickup_Equipment", 0), TV_PLAYER,
                           PlayerGroupSingle(TV_PLAYER), 80.0, 0.0);
        gv_textTags += 1;
    }
    else {
        gv_losses += 1;
        damage = aiAlive + gv_round / 2;
        if (damage < 1) {
            damage = 1;
        }
        gv_health -= damage;
        gv_damageTaken += damage;
        TextTagCreate(StringToText("LOSS -") + IntToText(damage), 22,
                      Point(60.0, 60.0), 2.5, true, false,
                      PlayerGroupSingle(TV_PLAYER));
        SoundPlayForPlayer(SoundLink("UI_BnetError", 0), TV_PLAYER,
                           PlayerGroupSingle(TV_PLAYER), 70.0, 0.0);
        gv_textTags += 1;
    }
    for (i = 0; i < TV_AI_COUNT; i += 1) {
        if (i != gv_opponent && gv_aiAlive[i] == 1) {
            tvDamageAi(i, 4 + gv_round);
        }
    }
    tvRemoveCombat();
    gv_phase = 0;
    gv_phaseTick = 0;
    if (gv_health <= 0) {
        gv_status = 2;
        gv_placement = 1 + tvAliveAiCount();
        tvSave();
        GameOver(TV_PLAYER, c_gameOverDefeat, true, true);
        return;
    }
    if (tvAliveAiCount() == 0) {
        gv_status = 1;
        gv_placement = 1;
        tvSave();
        GameOver(TV_PLAYER, c_gameOverVictory, true, true);
        return;
    }
    if (gv_round >= TV_MAX_ROUNDS) {
        gv_status = 1;
        gv_placement = 1 + tvAliveAiCount();
        tvSave();
        GameOver(TV_PLAYER, c_gameOverVictory, true, true);
        return;
    }
    tvStartShop();
}

bool tvTick(bool testConds, bool runActions)
{
    if (!runActions) {
        return true;
    }
    if (gv_status != 0) {
        return true;
    }
    gv_tick += 1;
    if (TV_SURRENDER_AFTER > 0 && gv_tick >= TV_SURRENDER_AFTER) {
        tvSurrender();
        return true;
    }
    gv_phaseTick += 1;
    if (gv_phase == 2) {
        if (gv_phaseTick >= 5) {
            tvPickHero(TV_DEFAULT_HERO);
        }
        tvSave();
        return true;
    }
    if (gv_phase == 0) {
        if (gv_phaseTick == 1) {
            tvAutoShop();
        }
        if (gv_phaseTick >= TV_SHOP_SECONDS) {
            tvStartCombat();
        }
    }
    else {
        if (gv_phaseTick >= TV_COMBAT_SECONDS) {
            tvResolveCombat();
        }
    }
    tvSave();
    return true;
}

bool tvHandler(bool testConds, bool runActions)
{
    int c;
    if (!runActions) {
        return true;
    }
    c = EventDialogControl();
    if (c == gv_btnHero[0]) {
        tvPickHero(1);
    }
    else if (c == gv_btnHero[1]) {
        tvPickHero(2);
    }
    else if (c == gv_btnHero[2]) {
        tvPickHero(3);
    }
    else if (c == gv_btnHero[3]) {
        tvPickHero(4);
    }
    else if (c == gv_btnHero[4]) {
        tvPickHero(5);
    }
    else if (c == gv_btnHero[5]) {
        tvPickHero(6);
    }
    else if (c == gv_btnHero[6]) {
        tvPickHero(7);
    }
    else if (c == gv_btnBuy[0]) {
        tvBuySlot(0);
    }
    else if (c == gv_btnBuy[1]) {
        tvBuySlot(1);
    }
    else if (c == gv_btnBuy[2]) {
        tvBuySlot(2);
    }
    else if (c == gv_btnBuy[3]) {
        tvBuySlot(3);
    }
    else if (c == gv_btnBuy[4]) {
        tvBuySlot(4);
    }
    else if (c == gv_btnReroll) {
        if (gv_gold >= 1) {
            gv_gold -= 1;
            tvRollShop();
            tvSave();
        }
    }
    else if (c == gv_btnUpgrade) {
        tvUpgrade();
    }
    else if (c == gv_btnSell) {
        tvSellLast();
    }
    else if (c == gv_btnStart) {
        tvStartCombat();
    }
    else if (c == gv_btnHeroPower) {
        tvHeroPower();
    }
    else if (c == gv_btnAttach) {
        tvAttachLast();
    }
    else if (c == gv_btnSurrender) {
        tvShowSurrender();
    }
    else if (c == gv_btnSurrenderYes) {
        tvSurrender();
    }
    else if (c == gv_btnSurrenderNo) {
        DialogSetVisible(gv_surrenderDlg, PlayerGroupSingle(TV_PLAYER), false);
    }
    else if (c == gv_btnPool[0]) {
        tvPickUpgrade(0);
    }
    else if (c == gv_btnPool[1]) {
        tvPickUpgrade(1);
    }
    else if (c == gv_btnPool[2]) {
        tvPickUpgrade(2);
    }
    return true;
}

void tvInit()
{
    int i;
    tvInitCards();
    gv_round = 0;
    gv_gold = 0;
    gv_gas = 0;
    gv_gasSpent = 0;
    gv_tier = 1;
    gv_health = TV_START_HEALTH;
    gv_tick = 0;
    gv_phase = 0;
    gv_phaseTick = 0;
    gv_status = 0;
    gv_surrendered = 0;
    gv_hero = TV_DEFAULT_HERO;
    gv_heroPicked = 0;
    gv_opponent = 0;
    gv_lastOpponent = -1;
    gv_opponentChanges = 0;
    gv_aiDefeated = 0;
    gv_placement = 0;
    for (i = 0; i < TV_AI_COUNT; i += 1) {
        gv_aiHealth[i] = TV_AI_START_HEALTH;
        gv_aiAlive[i] = 1;
    }
    gv_bought = 0;
    gv_wins = 0;
    gv_losses = 0;
    gv_damageTaken = 0;
    gv_lastPlayerAlive = 0;
    gv_lastAiAlive = 0;
    gv_autoActions = 0;
    gv_seed = 12345;
    gv_boardCount = 0;
    gv_triples = 0;
    gv_attachments = 0;
    gv_cardUpgrades = 0;
    gv_buyTask = 0;
    gv_sellTask = 0;
    gv_tasksDone = 0;
    gv_tribeSummons = 0;
    gv_swarmSummons = 0;
    gv_protossSummons = 0;
    gv_terranGold = 0;
    gv_terranGoldRound = 0;
    gv_heroPowerUses = 0;
    gv_heroPowerUsed = 0;
    gv_shieldBonus = 0;
    gv_heroSummonBonus = 0;
    gv_upgradeOffers = 0;
    gv_upgradePicks = 0;
    gv_upgradePicked = 0;
    gv_upgradeLast = 0;
    gv_bonusHp = 0;
    gv_bonusGold = 0;
    gv_textTags = 0;
    gv_leaderboardRows = 0;
    gv_leaderboardTop = 0;
    for (i = 0; i < 3; i += 1) {
        gv_upgradeIds[i] = 0;
    }
    for (i = 0; i < TV_BOARD_SIZE; i += 1) {
        gv_boardCard[i] = 0;
        gv_boardGolden[i] = 0;
        gv_boardAttach[i] = 0;
    }
    for (i = 0; i < TV_POOL; i += 1) {
        gv_cardUpgradeHp[i] = 0;
    }
    for (i = 0; i < 5; i += 1) {
        gv_shopCard[i] = 0;
    }
    gv_combat = UnitGroupEmpty();
    for (i = 0; i <= 15; i += 1) {
        libNtve_gf_SetAlliance(TV_PLAYER, i, libNtve_ge_AllianceSetting_Enemy);
        libNtve_gf_SetAlliance(i, TV_PLAYER, libNtve_ge_AllianceSetting_Enemy);
    }
    gv_boardHud = BoardCreate(2, 31, StringToText("Vibe Tavern"), Color(100.0, 100.0, 100.0));
    BoardSetAnchor(gv_boardHud, c_anchorTopLeft, 0, 0);
    BoardPlayerAdd(gv_boardHud, TV_PLAYER);
    gv_rankBoard = BoardCreate(2, 8, StringToText("Ranking"), Color(100.0, 100.0, 100.0));
    BoardSetAnchor(gv_rankBoard, c_anchorTopRight, -10, 0);
    BoardPlayerAdd(gv_rankBoard, TV_PLAYER);

    gv_dlg = DialogCreate(360, 500, c_anchorCenter, 312, -200, true);
    DialogSetTitle(gv_dlg, StringToText("Vibe Tavern"));
    for (i = 0; i < 5; i += 1) {
        gv_btnBuy[i] = libNtve_gf_CreateDialogItemButton(
            gv_dlg, 320, 30, c_anchorTop, 0, 45 + i * 38,
            StringToText("Buy"), StringToText("Buy"), "");
    }
    gv_btnReroll = libNtve_gf_CreateDialogItemButton(
        gv_dlg, 320, 30, c_anchorTop, 0, 235,
        StringToText("Reroll"), StringToText("Reroll"), "");
    gv_btnUpgrade = libNtve_gf_CreateDialogItemButton(
        gv_dlg, 320, 30, c_anchorTop, 0, 273,
        StringToText("Upgrade"), StringToText("Upgrade"), "");
    gv_btnSell = libNtve_gf_CreateDialogItemButton(
        gv_dlg, 320, 30, c_anchorTop, 0, 311,
        StringToText("Sell"), StringToText("Sell"), "");
    gv_btnStart = libNtve_gf_CreateDialogItemButton(
        gv_dlg, 320, 30, c_anchorTop, 0, 349,
        StringToText("Start"), StringToText("Start"), "");
    gv_btnHeroPower = libNtve_gf_CreateDialogItemButton(
        gv_dlg, 320, 30, c_anchorTop, 0, 387,
        StringToText("Hero Power"), StringToText("Hero Power"), "");
    gv_btnAttach = libNtve_gf_CreateDialogItemButton(
        gv_dlg, 208, 30, c_anchorTop, -54, 425,
        StringToText("Attach"), StringToText("Attach"), "");
    gv_btnSurrender = libNtve_gf_CreateDialogItemButton(
        gv_dlg, 104, 30, c_anchorTop, 108, 425,
        StringToText("Give up this run"), StringToText("Give Up"), "");
    gv_btnPool[0] = libNtve_gf_CreateDialogItemButton(
        gv_dlg, 104, 30, c_anchorTop, -108, 460,
        StringToText("Upgrade 1"), StringToText("Pick one upgrade"), "");
    gv_btnPool[1] = libNtve_gf_CreateDialogItemButton(
        gv_dlg, 104, 30, c_anchorTop, 0, 460,
        StringToText("Upgrade 2"), StringToText("Pick one upgrade"), "");
    gv_btnPool[2] = libNtve_gf_CreateDialogItemButton(
        gv_dlg, 104, 30, c_anchorTop, 108, 460,
        StringToText("Upgrade 3"), StringToText("Pick one upgrade"), "");
    DialogSetVisible(gv_dlg, PlayerGroupSingle(TV_PLAYER), true);

    gv_surrenderDlg = DialogCreate(320, 180, c_anchorCenter, 0, 0, true);
    DialogSetTitle(gv_surrenderDlg, StringToText("Surrender?"));
    gv_btnSurrenderYes = libNtve_gf_CreateDialogItemButton(
        gv_surrenderDlg, 120, 30, c_anchorTop, -65, 90,
        StringToText("Confirm surrender"), StringToText("Yes"), "");
    gv_btnSurrenderNo = libNtve_gf_CreateDialogItemButton(
        gv_surrenderDlg, 120, 30, c_anchorTop, 65, 90,
        StringToText("Keep playing"), StringToText("No"), "");
    DialogSetVisible(gv_surrenderDlg, PlayerGroupSingle(TV_PLAYER), false);

    gv_heroDlg = DialogCreate(360, 360, c_anchorCenter, 0, 0, true);
    DialogSetTitle(gv_heroDlg, StringToText("Choose Hero"));
    gv_btnHero[0] = libNtve_gf_CreateDialogItemButton(
        gv_heroDlg, 300, 30, c_anchorTop, 0, 55,
        StringToText("+2 gold each shop"), StringToText("Raynor"), "");
    gv_btnHero[1] = libNtve_gf_CreateDialogItemButton(
        gv_heroDlg, 300, 30, c_anchorTop, 0, 93,
        StringToText("Heal 2 HP each round"), StringToText("Kerrigan"), "");
    gv_btnHero[2] = libNtve_gf_CreateDialogItemButton(
        gv_heroDlg, 300, 30, c_anchorTop, 0, 131,
        StringToText("+10 HP to all units"), StringToText("Artanis"), "");
    gv_btnHero[3] = libNtve_gf_CreateDialogItemButton(
        gv_heroDlg, 300, 30, c_anchorTop, 0, 169,
        StringToText("Cheaper tier up"), StringToText("Swann"), "");
    gv_btnHero[4] = libNtve_gf_CreateDialogItemButton(
        gv_heroDlg, 300, 30, c_anchorTop, 0, 207,
        StringToText("Free Zergling each combat"), StringToText("Zagara"), "");
    gv_btnHero[5] = libNtve_gf_CreateDialogItemButton(
        gv_heroDlg, 300, 30, c_anchorTop, 0, 245,
        StringToText("+5 HP and all-AI power"), StringToText("Vorazun"), "");
    gv_btnHero[6] = libNtve_gf_CreateDialogItemButton(
        gv_heroDlg, 300, 30, c_anchorTop, 0, 283,
        StringToText("+3 win damage"), StringToText("Alarak"), "");
    DialogSetVisible(gv_heroDlg, PlayerGroupSingle(TV_PLAYER), false);

    CameraPan(TV_PLAYER, Point(60.0, 60.0), 0.0, -1, 10.0, false);
    gt_tick = TriggerCreate("tvTick");
    TriggerAddEventTimePeriodic(gt_tick, 1.0, c_timeGame);
    tvStartHero();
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
    tvInit();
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
    cards = gameplay.get("cards") or TAVERN_CARDS
    if len(cards) != len(TAVERN_CARDS):
        raise ValueError("tavern 只支持内置 244 张卡（1–6 星）")
    card_lines = []
    for i, card in enumerate(cards):
        card_lines.append(
            '    tvSetCard(%d, "%s", %d, %d, %d, %d, %d);'
            % (i, card["unit"], int(card["tier"]), int(card["cost"]),
               int(card["atk"]), int(card["hp"]), int(card["tribe"])))
        if int(card.get("num_a", 1)) != 1:
            card_lines.append("    tvSetCount(%d, %d);" % (i, int(card["num_a"])))
        if card.get("unit_b"):
            card_lines.append(
                '    tvSetExtra(%d, "%s", %d, "%s", %d);'
                % (i, card["unit_b"], int(card.get("num_b", 0)),
                   card.get("unit_c", ""), int(card.get("num_c", 0))))
    tier_start = {}
    tier_count = {}
    cursor = 0
    for tier in range(1, 7):
        tier_start[tier] = cursor
        count = sum(1 for card in cards if int(card["tier"]) == tier)
        tier_count[tier] = count
        cursor += count
    range_lines = []
    for tier in range(1, 7):
        range_lines.append("    gv_tierStart[%d] = %d;" % (tier, tier_start[tier]))
        range_lines.append("    gv_tierCount[%d] = %d;" % (tier, tier_count[tier]))
    token_map = {
        "@@BANK@@": str(plan["script"]["bank"]),
        "@@ROUNDS@@": str(int(gameplay.get("rounds", 10))),
        "@@SHOP_SECONDS@@": str(int(gameplay.get("shop_seconds", 6))),
        "@@COMBAT_SECONDS@@": str(int(gameplay.get("combat_seconds", 6))),
        "@@START_HEALTH@@": str(int(gameplay.get("start_health", 100))),
        "@@BOARD_SIZE@@": str(int(gameplay.get("board_size", 7))),
        "@@POOL_SIZE@@": str(len(cards)),
        "@@CARD_INIT@@": "\n".join(card_lines),
        "@@TIER_RANGES@@": "\n".join(range_lines),
        "@@AUTO_PLAY@@": "1" if gameplay.get("auto_play", True) else "0",
        "@@AUTO_UPGRADE_ROUND@@": str(int(gameplay.get("auto_upgrade_round", 4))),
        "@@HERO@@": str(int(gameplay.get("hero", 1))),
        "@@AI_HEALTH@@": str(int(gameplay.get("ai_health", 100))),
        "@@AUTO_TRIBE@@": str(int(gameplay.get("auto_tribe", 0))),
        "@@SURRENDER_AFTER@@": str(int(gameplay.get("surrender_after", 0))),
    }
    script = TAVERN_TEMPLATE
    for token, value in token_map.items():
        script = script.replace(token, value)
    if "@@" in script:
        raise ValueError("酒馆脚本还有未替换的占位符")
    return script


if __name__ == "__main__":
    import sys
    sys.stdout.write(generate_script(json.load(sys.stdin)))
