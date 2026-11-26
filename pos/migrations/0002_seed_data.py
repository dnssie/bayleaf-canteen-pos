"""Seeds the two demo accounts and the starting menu, so the application is
usable immediately after `migrate` — matching canteen_pos_database.sql's
INSERT statements (including the same password hashes; see pos/security.py's
`__main__` block for how they were produced) and pos/tests/fakes.py's seed
data, which the offline tests check against.
"""
from django.db import migrations

MENU_ITEMS = [
    # id, name, category, price (pesos), image, active
    ("adobo", "Chicken Adobo", "Ulam", "55.00", "0319a.png", True),
    ("menudo", "Pork Menudo", "Ulam", "50.00", "f9381.png", True),
    ("giniling", "Pork Giniling", "Ulam", "45.00", "821cd.png", True),
    ("afritada", "Chicken Afritada", "Ulam", "55.00", "dda82.png", True),
    ("sinigang", "Pork Sinigang", "Ulam", "55.00", "b63e3.png", True),
    ("bistek", "Bistek Tagalog", "Ulam", "60.00", "95ec0.png", True),
    ("chicken", "Fried Chicken", "Ulam", "55.00", "e3369.png", True),
    ("bicol", "Pork Bicol Express", "Ulam", "55.00", None, False),
    ("bbq", "Pork BBQ", "Ulam", "35.00", "69b2f.png", True),
    ("fish", "Fried Fish", "Ulam", "45.00", "2fb7c.png", True),
    ("pinakbet", "Pinakbet", "Gulay", "35.00", "b848c.png", True),
    ("sayote", "Ginisang Sayote", "Gulay", "30.00", "495b9.png", True),
    ("monggo", "Ginisang Monggo", "Gulay", "30.00", "aafa3.png", True),
    ("chopsuey", "Chopsuey", "Gulay", "35.00", "63476.png", True),
    ("ampalaya", "Ginisang Ampalaya", "Gulay", "30.00", "79555.png", True),
    ("laing", "Laing", "Gulay", "35.00", "ea7b2.png", True),
    ("steamed", "Steamed Rice", "Rice", "15.00", "fee3e.png", True),
    ("fried", "Fried Rice", "Rice", "20.00", "038fc.png", True),
    ("chips", "Assorted Chips", "Add-ons", "10.00", "28115.png", True),
]

# username, password_hash, name, role — demo password for both is "BayleafDemo1!"; see
# pos/security.py's `__main__` block for how these two hashes were produced.
USERS = [
    ("mia.santos", "pbkdf2_sha256$390000$a3f6e1c2b4d5f60718293a4b5c6d7e8f$01a1e244aec484d7c5df4f8b1a7b681470470843babafb0359c4f06303d9ae52", "Mia Santos", "cashier"),
    ("ana.reyes", "pbkdf2_sha256$390000$7e8f9a0b1c2d3e4f5061728394a5b6c7$3cf8ec1a8c253ca828c973d03112236fcd46591fca979b6209c47bad6d84b1a2", "Ana Reyes", "admin"),
]


def seed(apps, schema_editor):
    MenuItem = apps.get_model("pos", "MenuItem")
    User = apps.get_model("pos", "User")
    for item_id, name, category, price, image, active in MENU_ITEMS:
        MenuItem.objects.get_or_create(id=item_id, defaults={"name": name, "category": category, "price": price, "image": image, "active": active})
    for username, password_hash, name, role in USERS:
        User.objects.get_or_create(username=username, defaults={"password_hash": password_hash, "name": name, "role": role})


def unseed(apps, schema_editor):
    apps.get_model("pos", "MenuItem").objects.filter(id__in=[row[0] for row in MENU_ITEMS]).delete()
    apps.get_model("pos", "User").objects.filter(username__in=[row[0] for row in USERS]).delete()


class Migration(migrations.Migration):

    dependencies = [("pos", "0001_initial")]
    operations = [migrations.RunPython(seed, unseed)]
