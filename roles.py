"""Game initial stat facts; source: Inkyu-Zero/MAAZMXY4 agent/adventure_logic.py.
Data license and notices are in data/. User's live 小玉 frame matches the values.
Order is 战力、智慧、魅力、灵巧、运气、健康.
"""
ROLES={
    '小猴（悟空）':(5,4,3,4,4,4),
    '小唐（唐僧）':(4,5,5,3,4,3),
    '小猪（八戒）':(4,3,3,3,3,6),
    '小沙（沙僧）':(3,4,3,6,3,3),
    '小白（白龙）':(3,4,4,4,5,4),
    '小玉（玉兔）':(3,4,5,6,3,3),
    '小吒（哪吒）':(4,4,4,4,3,5),
}
def role_from_text(text):
    clean=''.join(text.split())
    for role in ROLES:
        if clean==role[:2] or clean==role[3:-1]:return role
    return None
def initial_fallback(role,attrs):
    # Only caller may use this on confirmed first question. Reject conflicts.
    if role not in ROLES:return None
    expected=ROLES[role]
    return expected if all(a is None or a==b for a,b in zip(attrs,expected)) else None
