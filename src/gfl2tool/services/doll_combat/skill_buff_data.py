"""RC237 reviewed partial display scalars and direct skill-category guards.

Never execute a linked child buff or infer its activation. Conditional values
are not general panel stats and are not inherited by callbacks.
"""

# Makiatto: explicit 3-stack attack buff; removal is observed, not automatic.
ADDITIONAL_SCALARS = {
    1034050131: ('필승의 신념', 3, 0, 1, 1, ((0, 'attack_percent', 100, 10),)),
}

# Mechty: the parent display agrees with the linked crit scalar (1051090823).
# These are display-level effects, not a second replay of that child.
# (raw skill category, channel, value, linked raw scalar buff)
CONDITIONAL_SCALARS = {
    1051090821: (3, 'critical_rate_pp', 30, 1051090823),
    1051090861: (3, 'critical_rate_pp', 30, 1051090823),
}
