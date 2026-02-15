"""Deterministic synthetic data generator for restaurant menus.

Usage:
    python -m basket_reco.data.generate_synth_data --seed 42 --output ./menu.db
"""

from __future__ import annotations

import argparse
import json
import random
import sqlite3
import uuid
from pathlib import Path
from typing import Any

# ---------------------------------------------------------------------------
# Cuisine dish templates
# ---------------------------------------------------------------------------
# Each template: (name, veg, vegan, gf, allergens, spicy, cal_lo, cal_hi, tags)

_CUISINE_TEMPLATES: dict[str, dict[str, list[dict[str, Any]]]] = {
    "Egyptian": {
        "main": [
            {"name": "Koshari", "veg": True, "vegan": True, "gf": False, "allergens": ["gluten"], "spicy": 1, "cal": (450, 650), "tags": ["comfort", "filling"]},
            {"name": "Molokhia with Rice", "veg": False, "vegan": False, "gf": True, "allergens": [], "spicy": 0, "cal": (400, 550), "tags": ["traditional"]},
            {"name": "Grilled Kofta Plate", "veg": False, "vegan": False, "gf": True, "allergens": [], "spicy": 1, "cal": (500, 700), "tags": ["grilled", "high_protein"]},
            {"name": "Fattah", "veg": False, "vegan": False, "gf": False, "allergens": ["gluten", "dairy"], "spicy": 0, "cal": (600, 800), "tags": ["traditional", "festive"]},
            {"name": "Hawawshi", "veg": False, "vegan": False, "gf": False, "allergens": ["gluten"], "spicy": 1, "cal": (500, 700), "tags": ["comfort"]},
            {"name": "Mixed Grill Plate", "veg": False, "vegan": False, "gf": True, "allergens": [], "spicy": 1, "cal": (600, 900), "tags": ["grilled", "high_protein"]},
            {"name": "Sayadeya Fish", "veg": False, "vegan": False, "gf": True, "allergens": ["seafood"], "spicy": 0, "cal": (400, 600), "tags": ["seafood"]},
            {"name": "Mahshi Vegetables", "veg": True, "vegan": True, "gf": True, "allergens": [], "spicy": 0, "cal": (350, 500), "tags": ["traditional", "light"]},
            {"name": "Bamia with Rice", "veg": True, "vegan": True, "gf": True, "allergens": [], "spicy": 0, "cal": (350, 500), "tags": ["traditional", "light"]},
            {"name": "Grilled Chicken Plate", "veg": False, "vegan": False, "gf": True, "allergens": [], "spicy": 0, "cal": (450, 650), "tags": ["grilled", "high_protein"]},
        ],
        "side": [
            {"name": "Ta'ameya (Falafel)", "veg": True, "vegan": True, "gf": False, "allergens": ["gluten", "sesame"], "spicy": 0, "cal": (200, 350), "tags": ["fried"]},
            {"name": "Ful Medames", "veg": True, "vegan": True, "gf": True, "allergens": [], "spicy": 0, "cal": (250, 350), "tags": ["high_protein"]},
            {"name": "Baba Ganoush", "veg": True, "vegan": True, "gf": True, "allergens": ["sesame"], "spicy": 0, "cal": (150, 250), "tags": ["light"]},
            {"name": "Tahini Salad", "veg": True, "vegan": True, "gf": True, "allergens": ["sesame"], "spicy": 0, "cal": (100, 200), "tags": ["light"]},
        ],
        "drink": [
            {"name": "Karkade", "veg": True, "vegan": True, "gf": True, "allergens": [], "spicy": 0, "cal": (50, 100), "tags": ["traditional"]},
            {"name": "Sugarcane Juice", "veg": True, "vegan": True, "gf": True, "allergens": [], "spicy": 0, "cal": (100, 150), "tags": ["fresh"]},
            {"name": "Mango Juice", "veg": True, "vegan": True, "gf": True, "allergens": [], "spicy": 0, "cal": (120, 180), "tags": ["fresh"]},
        ],
        "dessert": [
            {"name": "Om Ali", "veg": True, "vegan": False, "gf": False, "allergens": ["gluten", "dairy", "nuts"], "spicy": 0, "cal": (350, 500), "tags": ["traditional"]},
            {"name": "Kunafa", "veg": True, "vegan": False, "gf": False, "allergens": ["gluten", "dairy", "nuts"], "spicy": 0, "cal": (400, 600), "tags": ["traditional"]},
            {"name": "Basbousa", "veg": True, "vegan": False, "gf": False, "allergens": ["gluten", "dairy", "egg"], "spicy": 0, "cal": (300, 450), "tags": ["traditional"]},
        ],
    },
    "Italian": {
        "main": [
            {"name": "Margherita Pizza", "veg": True, "vegan": False, "gf": False, "allergens": ["gluten", "dairy"], "spicy": 0, "cal": (600, 850), "tags": ["comfort"]},
            {"name": "Pasta Carbonara", "veg": False, "vegan": False, "gf": False, "allergens": ["gluten", "dairy", "egg"], "spicy": 0, "cal": (550, 750), "tags": ["comfort"]},
            {"name": "Chicken Parmigiana", "veg": False, "vegan": False, "gf": False, "allergens": ["gluten", "dairy", "egg"], "spicy": 0, "cal": (600, 800), "tags": ["comfort"]},
            {"name": "Mushroom Risotto", "veg": True, "vegan": False, "gf": True, "allergens": ["dairy"], "spicy": 0, "cal": (450, 650), "tags": ["comfort"]},
            {"name": "Lasagna", "veg": False, "vegan": False, "gf": False, "allergens": ["gluten", "dairy", "egg"], "spicy": 0, "cal": (650, 900), "tags": ["comfort", "filling"]},
            {"name": "Penne Arrabbiata", "veg": True, "vegan": True, "gf": False, "allergens": ["gluten"], "spicy": 2, "cal": (400, 600), "tags": ["light"]},
            {"name": "Grilled Salmon Fillet", "veg": False, "vegan": False, "gf": True, "allergens": ["seafood"], "spicy": 0, "cal": (450, 600), "tags": ["light", "high_protein"]},
            {"name": "Spaghetti Bolognese", "veg": False, "vegan": False, "gf": False, "allergens": ["gluten"], "spicy": 0, "cal": (500, 700), "tags": ["comfort"]},
            {"name": "Eggplant Parmigiana", "veg": True, "vegan": False, "gf": False, "allergens": ["gluten", "dairy"], "spicy": 0, "cal": (400, 600), "tags": ["comfort"]},
            {"name": "Quattro Formaggi Pizza", "veg": True, "vegan": False, "gf": False, "allergens": ["gluten", "dairy"], "spicy": 0, "cal": (700, 950), "tags": ["comfort", "filling"]},
        ],
        "side": [
            {"name": "Garlic Bread", "veg": True, "vegan": False, "gf": False, "allergens": ["gluten", "dairy"], "spicy": 0, "cal": (200, 350), "tags": ["comfort"]},
            {"name": "Caesar Salad", "veg": True, "vegan": False, "gf": False, "allergens": ["dairy", "egg", "gluten"], "spicy": 0, "cal": (200, 350), "tags": ["light"]},
            {"name": "Caprese Salad", "veg": True, "vegan": False, "gf": True, "allergens": ["dairy"], "spicy": 0, "cal": (150, 250), "tags": ["light"]},
            {"name": "Bruschetta", "veg": True, "vegan": True, "gf": False, "allergens": ["gluten"], "spicy": 0, "cal": (150, 250), "tags": ["light"]},
        ],
        "drink": [
            {"name": "Espresso", "veg": True, "vegan": True, "gf": True, "allergens": [], "spicy": 0, "cal": (5, 15), "tags": ["hot"]},
            {"name": "Italian Lemonade", "veg": True, "vegan": True, "gf": True, "allergens": [], "spicy": 0, "cal": (80, 140), "tags": ["fresh"]},
            {"name": "Sparkling Water", "veg": True, "vegan": True, "gf": True, "allergens": [], "spicy": 0, "cal": (0, 5), "tags": ["light"]},
        ],
        "dessert": [
            {"name": "Tiramisu", "veg": True, "vegan": False, "gf": False, "allergens": ["gluten", "dairy", "egg"], "spicy": 0, "cal": (350, 500), "tags": ["traditional"]},
            {"name": "Panna Cotta", "veg": True, "vegan": False, "gf": True, "allergens": ["dairy"], "spicy": 0, "cal": (250, 400), "tags": ["light"]},
            {"name": "Gelato Cup", "veg": True, "vegan": False, "gf": True, "allergens": ["dairy"], "spicy": 0, "cal": (200, 350), "tags": ["sweet"]},
        ],
    },
    "Indian": {
        "main": [
            {"name": "Butter Chicken", "veg": False, "vegan": False, "gf": True, "allergens": ["dairy", "nuts"], "spicy": 2, "cal": (500, 700), "tags": ["comfort"]},
            {"name": "Paneer Tikka Masala", "veg": True, "vegan": False, "gf": True, "allergens": ["dairy"], "spicy": 2, "cal": (450, 650), "tags": ["comfort"]},
            {"name": "Chicken Biryani", "veg": False, "vegan": False, "gf": True, "allergens": ["nuts"], "spicy": 2, "cal": (550, 750), "tags": ["filling"]},
            {"name": "Dal Makhani", "veg": True, "vegan": False, "gf": True, "allergens": ["dairy"], "spicy": 1, "cal": (350, 500), "tags": ["comfort", "high_protein"]},
            {"name": "Palak Paneer", "veg": True, "vegan": False, "gf": True, "allergens": ["dairy"], "spicy": 1, "cal": (400, 550), "tags": ["light"]},
            {"name": "Tandoori Chicken", "veg": False, "vegan": False, "gf": True, "allergens": ["dairy"], "spicy": 2, "cal": (400, 600), "tags": ["grilled", "high_protein"]},
            {"name": "Lamb Rogan Josh", "veg": False, "vegan": False, "gf": True, "allergens": [], "spicy": 3, "cal": (500, 700), "tags": ["comfort"]},
            {"name": "Chana Masala", "veg": True, "vegan": True, "gf": True, "allergens": [], "spicy": 2, "cal": (350, 500), "tags": ["high_protein"]},
            {"name": "Vegetable Korma", "veg": True, "vegan": False, "gf": True, "allergens": ["dairy", "nuts"], "spicy": 1, "cal": (400, 550), "tags": ["comfort"]},
            {"name": "Fish Curry", "veg": False, "vegan": False, "gf": True, "allergens": ["seafood"], "spicy": 2, "cal": (400, 600), "tags": ["light"]},
        ],
        "side": [
            {"name": "Naan Bread", "veg": True, "vegan": False, "gf": False, "allergens": ["gluten", "dairy"], "spicy": 0, "cal": (200, 300), "tags": ["comfort"]},
            {"name": "Raita", "veg": True, "vegan": False, "gf": True, "allergens": ["dairy"], "spicy": 0, "cal": (50, 100), "tags": ["light"]},
            {"name": "Samosa (2 pcs)", "veg": True, "vegan": True, "gf": False, "allergens": ["gluten"], "spicy": 1, "cal": (250, 400), "tags": ["fried"]},
            {"name": "Papadum", "veg": True, "vegan": True, "gf": True, "allergens": [], "spicy": 0, "cal": (50, 100), "tags": ["light"]},
        ],
        "drink": [
            {"name": "Mango Lassi", "veg": True, "vegan": False, "gf": True, "allergens": ["dairy"], "spicy": 0, "cal": (150, 250), "tags": ["sweet"]},
            {"name": "Masala Chai", "veg": True, "vegan": False, "gf": True, "allergens": ["dairy"], "spicy": 1, "cal": (80, 150), "tags": ["hot"]},
            {"name": "Fresh Lime Soda", "veg": True, "vegan": True, "gf": True, "allergens": [], "spicy": 0, "cal": (60, 100), "tags": ["fresh"]},
        ],
        "dessert": [
            {"name": "Gulab Jamun", "veg": True, "vegan": False, "gf": False, "allergens": ["gluten", "dairy"], "spicy": 0, "cal": (300, 450), "tags": ["sweet"]},
            {"name": "Kulfi", "veg": True, "vegan": False, "gf": True, "allergens": ["dairy", "nuts"], "spicy": 0, "cal": (200, 350), "tags": ["sweet"]},
            {"name": "Rasmalai", "veg": True, "vegan": False, "gf": True, "allergens": ["dairy", "nuts"], "spicy": 0, "cal": (250, 400), "tags": ["sweet"]},
        ],
    },
    "Sushi": {
        "main": [
            {"name": "California Roll (8 pcs)", "veg": False, "vegan": False, "gf": True, "allergens": ["seafood", "sesame", "soy"], "spicy": 0, "cal": (300, 450), "tags": ["light"]},
            {"name": "Salmon Sashimi", "veg": False, "vegan": False, "gf": True, "allergens": ["seafood", "soy"], "spicy": 0, "cal": (200, 350), "tags": ["light", "high_protein"]},
            {"name": "Teriyaki Chicken Bowl", "veg": False, "vegan": False, "gf": True, "allergens": ["soy", "sesame"], "spicy": 0, "cal": (450, 650), "tags": ["filling"]},
            {"name": "Miso Ramen", "veg": False, "vegan": False, "gf": False, "allergens": ["gluten", "soy", "egg"], "spicy": 1, "cal": (500, 700), "tags": ["comfort"]},
            {"name": "Vegetable Tempura Roll", "veg": True, "vegan": True, "gf": False, "allergens": ["gluten", "soy"], "spicy": 0, "cal": (300, 450), "tags": ["fried"]},
            {"name": "Avocado Maki (8 pcs)", "veg": True, "vegan": True, "gf": True, "allergens": ["soy", "sesame"], "spicy": 0, "cal": (250, 400), "tags": ["light"]},
            {"name": "Tuna Nigiri Set", "veg": False, "vegan": False, "gf": True, "allergens": ["seafood", "soy"], "spicy": 0, "cal": (250, 400), "tags": ["light", "high_protein"]},
            {"name": "Chicken Katsu Curry", "veg": False, "vegan": False, "gf": False, "allergens": ["gluten", "soy", "egg"], "spicy": 1, "cal": (550, 750), "tags": ["comfort", "filling"]},
            {"name": "Shrimp Tempura Roll", "veg": False, "vegan": False, "gf": False, "allergens": ["gluten", "seafood", "soy"], "spicy": 0, "cal": (350, 500), "tags": ["fried"]},
            {"name": "Tofu Teriyaki Bowl", "veg": True, "vegan": True, "gf": True, "allergens": ["soy", "sesame"], "spicy": 0, "cal": (400, 550), "tags": ["light", "high_protein"]},
        ],
        "side": [
            {"name": "Edamame", "veg": True, "vegan": True, "gf": True, "allergens": ["soy"], "spicy": 0, "cal": (100, 200), "tags": ["light"]},
            {"name": "Miso Soup", "veg": True, "vegan": False, "gf": True, "allergens": ["soy", "seafood"], "spicy": 0, "cal": (50, 100), "tags": ["light"]},
            {"name": "Gyoza (5 pcs)", "veg": False, "vegan": False, "gf": False, "allergens": ["gluten", "soy", "sesame"], "spicy": 0, "cal": (200, 350), "tags": ["fried"]},
            {"name": "Seaweed Salad", "veg": True, "vegan": True, "gf": True, "allergens": ["soy", "sesame"], "spicy": 0, "cal": (80, 150), "tags": ["light"]},
        ],
        "drink": [
            {"name": "Green Tea", "veg": True, "vegan": True, "gf": True, "allergens": [], "spicy": 0, "cal": (0, 10), "tags": ["hot"]},
            {"name": "Ramune Soda", "veg": True, "vegan": True, "gf": True, "allergens": [], "spicy": 0, "cal": (80, 130), "tags": ["sweet"]},
            {"name": "Iced Matcha Latte", "veg": True, "vegan": False, "gf": True, "allergens": ["dairy"], "spicy": 0, "cal": (100, 200), "tags": ["sweet"]},
        ],
        "dessert": [
            {"name": "Mochi Ice Cream (3 pcs)", "veg": True, "vegan": False, "gf": True, "allergens": ["dairy"], "spicy": 0, "cal": (200, 350), "tags": ["sweet"]},
            {"name": "Matcha Cheesecake", "veg": True, "vegan": False, "gf": False, "allergens": ["gluten", "dairy", "egg"], "spicy": 0, "cal": (300, 450), "tags": ["sweet"]},
            {"name": "Dorayaki", "veg": True, "vegan": False, "gf": False, "allergens": ["gluten", "egg"], "spicy": 0, "cal": (200, 300), "tags": ["traditional"]},
        ],
    },
    "Burgers": {
        "main": [
            {"name": "Classic Beef Burger", "veg": False, "vegan": False, "gf": False, "allergens": ["gluten", "sesame"], "spicy": 0, "cal": (550, 750), "tags": ["comfort"]},
            {"name": "Cheese Burger", "veg": False, "vegan": False, "gf": False, "allergens": ["gluten", "dairy", "sesame"], "spicy": 0, "cal": (600, 800), "tags": ["comfort"]},
            {"name": "Chicken Burger", "veg": False, "vegan": False, "gf": False, "allergens": ["gluten", "sesame"], "spicy": 0, "cal": (500, 700), "tags": ["comfort"]},
            {"name": "BBQ Bacon Burger", "veg": False, "vegan": False, "gf": False, "allergens": ["gluten", "dairy", "sesame"], "spicy": 1, "cal": (700, 950), "tags": ["comfort", "filling"]},
            {"name": "Mushroom Swiss Burger", "veg": False, "vegan": False, "gf": False, "allergens": ["gluten", "dairy", "sesame"], "spicy": 0, "cal": (600, 850), "tags": ["comfort"]},
            {"name": "Veggie Bean Burger", "veg": True, "vegan": True, "gf": False, "allergens": ["gluten", "sesame"], "spicy": 0, "cal": (400, 600), "tags": ["comfort"]},
            {"name": "Spicy Jalapeno Burger", "veg": False, "vegan": False, "gf": False, "allergens": ["gluten", "dairy", "sesame"], "spicy": 3, "cal": (600, 850), "tags": ["comfort"]},
            {"name": "Fish Burger", "veg": False, "vegan": False, "gf": False, "allergens": ["gluten", "seafood", "sesame"], "spicy": 0, "cal": (500, 700), "tags": ["light"]},
            {"name": "Double Stack Burger", "veg": False, "vegan": False, "gf": False, "allergens": ["gluten", "dairy", "sesame"], "spicy": 0, "cal": (900, 1200), "tags": ["filling"]},
            {"name": "Black Bean Burger", "veg": True, "vegan": True, "gf": False, "allergens": ["gluten", "sesame"], "spicy": 1, "cal": (400, 600), "tags": ["high_protein"]},
        ],
        "side": [
            {"name": "French Fries", "veg": True, "vegan": True, "gf": True, "allergens": [], "spicy": 0, "cal": (300, 450), "tags": ["fried", "comfort"]},
            {"name": "Onion Rings", "veg": True, "vegan": True, "gf": False, "allergens": ["gluten"], "spicy": 0, "cal": (250, 400), "tags": ["fried"]},
            {"name": "Coleslaw", "veg": True, "vegan": False, "gf": True, "allergens": ["egg"], "spicy": 0, "cal": (150, 250), "tags": ["light"]},
            {"name": "Mac & Cheese", "veg": True, "vegan": False, "gf": False, "allergens": ["gluten", "dairy"], "spicy": 0, "cal": (350, 500), "tags": ["comfort"]},
        ],
        "drink": [
            {"name": "Soft Drink", "veg": True, "vegan": True, "gf": True, "allergens": [], "spicy": 0, "cal": (100, 200), "tags": ["sweet"]},
            {"name": "Chocolate Milkshake", "veg": True, "vegan": False, "gf": True, "allergens": ["dairy"], "spicy": 0, "cal": (350, 550), "tags": ["sweet"]},
            {"name": "Iced Tea", "veg": True, "vegan": True, "gf": True, "allergens": [], "spicy": 0, "cal": (50, 100), "tags": ["fresh"]},
        ],
        "dessert": [
            {"name": "Chocolate Brownie", "veg": True, "vegan": False, "gf": False, "allergens": ["gluten", "dairy", "egg"], "spicy": 0, "cal": (350, 500), "tags": ["sweet"]},
            {"name": "Cheesecake Slice", "veg": True, "vegan": False, "gf": False, "allergens": ["gluten", "dairy", "egg"], "spicy": 0, "cal": (350, 500), "tags": ["sweet"]},
            {"name": "Apple Pie", "veg": True, "vegan": False, "gf": False, "allergens": ["gluten", "dairy"], "spicy": 0, "cal": (300, 450), "tags": ["traditional"]},
        ],
    },
    "Levantine": {
        "main": [
            {"name": "Chicken Shawarma Plate", "veg": False, "vegan": False, "gf": True, "allergens": [], "spicy": 1, "cal": (450, 650), "tags": ["grilled"]},
            {"name": "Lamb Kofta Plate", "veg": False, "vegan": False, "gf": True, "allergens": [], "spicy": 1, "cal": (500, 700), "tags": ["grilled", "high_protein"]},
            {"name": "Falafel Wrap", "veg": True, "vegan": True, "gf": False, "allergens": ["gluten", "sesame"], "spicy": 0, "cal": (400, 550), "tags": ["comfort"]},
            {"name": "Grilled Halloumi Plate", "veg": True, "vegan": False, "gf": True, "allergens": ["dairy"], "spicy": 0, "cal": (400, 550), "tags": ["grilled"]},
            {"name": "Mixed Shawarma Plate", "veg": False, "vegan": False, "gf": True, "allergens": [], "spicy": 1, "cal": (550, 750), "tags": ["grilled"]},
            {"name": "Fattoush with Chicken", "veg": False, "vegan": False, "gf": False, "allergens": ["gluten"], "spicy": 0, "cal": (350, 500), "tags": ["light"]},
            {"name": "Mansaf", "veg": False, "vegan": False, "gf": True, "allergens": ["dairy", "nuts"], "spicy": 0, "cal": (600, 850), "tags": ["traditional", "filling"]},
            {"name": "Kibbeh Plate", "veg": False, "vegan": False, "gf": False, "allergens": ["gluten", "nuts"], "spicy": 1, "cal": (450, 650), "tags": ["traditional"]},
            {"name": "Mujaddara", "veg": True, "vegan": True, "gf": True, "allergens": [], "spicy": 0, "cal": (350, 500), "tags": ["comfort", "high_protein"]},
            {"name": "Shish Tawook Plate", "veg": False, "vegan": False, "gf": True, "allergens": [], "spicy": 0, "cal": (400, 600), "tags": ["grilled", "high_protein"]},
        ],
        "side": [
            {"name": "Hummus", "veg": True, "vegan": True, "gf": True, "allergens": ["sesame"], "spicy": 0, "cal": (150, 250), "tags": ["light"]},
            {"name": "Fattoush Salad", "veg": True, "vegan": True, "gf": False, "allergens": ["gluten"], "spicy": 0, "cal": (100, 200), "tags": ["light"]},
            {"name": "Tabbouleh", "veg": True, "vegan": True, "gf": False, "allergens": ["gluten"], "spicy": 0, "cal": (100, 200), "tags": ["light"]},
            {"name": "Stuffed Grape Leaves", "veg": True, "vegan": True, "gf": True, "allergens": [], "spicy": 0, "cal": (150, 250), "tags": ["traditional"]},
        ],
        "drink": [
            {"name": "Ayran", "veg": True, "vegan": False, "gf": True, "allergens": ["dairy"], "spicy": 0, "cal": (60, 100), "tags": ["traditional"]},
            {"name": "Fresh Orange Juice", "veg": True, "vegan": True, "gf": True, "allergens": [], "spicy": 0, "cal": (80, 140), "tags": ["fresh"]},
            {"name": "Mint Lemonade", "veg": True, "vegan": True, "gf": True, "allergens": [], "spicy": 0, "cal": (80, 140), "tags": ["fresh"]},
        ],
        "dessert": [
            {"name": "Baklava (3 pcs)", "veg": True, "vegan": False, "gf": False, "allergens": ["gluten", "dairy", "nuts"], "spicy": 0, "cal": (300, 500), "tags": ["traditional"]},
            {"name": "Maamoul", "veg": True, "vegan": False, "gf": False, "allergens": ["gluten", "dairy", "nuts"], "spicy": 0, "cal": (200, 350), "tags": ["traditional"]},
            {"name": "Halva", "veg": True, "vegan": True, "gf": True, "allergens": ["sesame"], "spicy": 0, "cal": (250, 400), "tags": ["sweet"]},
        ],
    },
    "Healthy": {
        "main": [
            {"name": "Grilled Chicken Salad", "veg": False, "vegan": False, "gf": True, "allergens": [], "spicy": 0, "cal": (300, 450), "tags": ["light", "high_protein"]},
            {"name": "Quinoa Power Bowl", "veg": True, "vegan": True, "gf": True, "allergens": [], "spicy": 0, "cal": (350, 500), "tags": ["light", "high_protein"]},
            {"name": "Salmon Poke Bowl", "veg": False, "vegan": False, "gf": True, "allergens": ["seafood", "soy", "sesame"], "spicy": 1, "cal": (400, 550), "tags": ["light", "high_protein"]},
            {"name": "Acai Smoothie Bowl", "veg": True, "vegan": True, "gf": True, "allergens": ["nuts"], "spicy": 0, "cal": (300, 450), "tags": ["sweet"]},
            {"name": "Grilled Chicken Wrap", "veg": False, "vegan": False, "gf": False, "allergens": ["gluten"], "spicy": 0, "cal": (350, 500), "tags": ["light", "high_protein"]},
            {"name": "Lentil Soup Bowl", "veg": True, "vegan": True, "gf": True, "allergens": [], "spicy": 0, "cal": (250, 400), "tags": ["comfort", "high_protein"]},
            {"name": "Turkey Avocado Bowl", "veg": False, "vegan": False, "gf": True, "allergens": [], "spicy": 0, "cal": (400, 550), "tags": ["light", "high_protein"]},
            {"name": "Chickpea Buddha Bowl", "veg": True, "vegan": True, "gf": True, "allergens": [], "spicy": 0, "cal": (350, 500), "tags": ["light", "high_protein"]},
            {"name": "Grilled Fish with Veggies", "veg": False, "vegan": False, "gf": True, "allergens": ["seafood"], "spicy": 0, "cal": (350, 500), "tags": ["light", "high_protein"]},
            {"name": "Tofu Stir-fry Bowl", "veg": True, "vegan": True, "gf": True, "allergens": ["soy"], "spicy": 1, "cal": (300, 450), "tags": ["light", "high_protein"]},
        ],
        "side": [
            {"name": "Sweet Potato Fries", "veg": True, "vegan": True, "gf": True, "allergens": [], "spicy": 0, "cal": (200, 350), "tags": ["comfort"]},
            {"name": "Side Garden Salad", "veg": True, "vegan": True, "gf": True, "allergens": [], "spicy": 0, "cal": (50, 120), "tags": ["light"]},
            {"name": "Steamed Broccoli", "veg": True, "vegan": True, "gf": True, "allergens": [], "spicy": 0, "cal": (50, 100), "tags": ["light"]},
            {"name": "Hummus & Veggie Sticks", "veg": True, "vegan": True, "gf": True, "allergens": ["sesame"], "spicy": 0, "cal": (100, 200), "tags": ["light"]},
        ],
        "drink": [
            {"name": "Green Smoothie", "veg": True, "vegan": True, "gf": True, "allergens": [], "spicy": 0, "cal": (100, 200), "tags": ["fresh"]},
            {"name": "Detox Water", "veg": True, "vegan": True, "gf": True, "allergens": [], "spicy": 0, "cal": (5, 20), "tags": ["light"]},
            {"name": "Protein Shake", "veg": True, "vegan": False, "gf": True, "allergens": ["dairy"], "spicy": 0, "cal": (200, 350), "tags": ["high_protein"]},
        ],
        "dessert": [
            {"name": "Fresh Fruit Bowl", "veg": True, "vegan": True, "gf": True, "allergens": [], "spicy": 0, "cal": (100, 200), "tags": ["light"]},
            {"name": "Dark Chocolate Mousse", "veg": True, "vegan": False, "gf": True, "allergens": ["dairy", "egg"], "spicy": 0, "cal": (200, 350), "tags": ["sweet"]},
            {"name": "Chia Pudding", "veg": True, "vegan": True, "gf": True, "allergens": [], "spicy": 0, "cal": (150, 250), "tags": ["light"]},
        ],
    },
    "Desserts": {
        "main": [
            {"name": "Savoury Crepe", "veg": False, "vegan": False, "gf": False, "allergens": ["gluten", "dairy", "egg"], "spicy": 0, "cal": (350, 550), "tags": ["comfort"]},
            {"name": "Chicken Club Sandwich", "veg": False, "vegan": False, "gf": False, "allergens": ["gluten", "egg"], "spicy": 0, "cal": (400, 600), "tags": ["comfort"]},
            {"name": "Mushroom Omelette", "veg": True, "vegan": False, "gf": True, "allergens": ["egg", "dairy"], "spicy": 0, "cal": (300, 450), "tags": ["light"]},
            {"name": "Tuna Melt Panini", "veg": False, "vegan": False, "gf": False, "allergens": ["gluten", "dairy", "seafood"], "spicy": 0, "cal": (400, 600), "tags": ["comfort"]},
            {"name": "Veggie Wrap", "veg": True, "vegan": True, "gf": False, "allergens": ["gluten"], "spicy": 0, "cal": (300, 450), "tags": ["light"]},
            {"name": "Avocado Toast", "veg": True, "vegan": True, "gf": False, "allergens": ["gluten", "sesame"], "spicy": 0, "cal": (250, 400), "tags": ["light"]},
            {"name": "Eggs Benedict", "veg": True, "vegan": False, "gf": False, "allergens": ["gluten", "dairy", "egg"], "spicy": 0, "cal": (450, 650), "tags": ["comfort"]},
            {"name": "Grilled Veggie Panini", "veg": True, "vegan": True, "gf": False, "allergens": ["gluten"], "spicy": 0, "cal": (300, 450), "tags": ["light"]},
            {"name": "Smoked Salmon Bagel", "veg": False, "vegan": False, "gf": False, "allergens": ["gluten", "dairy", "seafood"], "spicy": 0, "cal": (350, 500), "tags": ["light"]},
            {"name": "Fruit Pancakes", "veg": True, "vegan": False, "gf": False, "allergens": ["gluten", "dairy", "egg"], "spicy": 0, "cal": (400, 600), "tags": ["sweet"]},
        ],
        "side": [
            {"name": "Fruit Salad Cup", "veg": True, "vegan": True, "gf": True, "allergens": [], "spicy": 0, "cal": (80, 150), "tags": ["light"]},
            {"name": "Yogurt Parfait", "veg": True, "vegan": False, "gf": True, "allergens": ["dairy", "nuts"], "spicy": 0, "cal": (150, 250), "tags": ["sweet"]},
            {"name": "Mini Croissant", "veg": True, "vegan": False, "gf": False, "allergens": ["gluten", "dairy", "egg"], "spicy": 0, "cal": (150, 250), "tags": ["sweet"]},
            {"name": "Hash Browns", "veg": True, "vegan": True, "gf": True, "allergens": [], "spicy": 0, "cal": (200, 300), "tags": ["fried"]},
        ],
        "drink": [
            {"name": "Cafe Latte", "veg": True, "vegan": False, "gf": True, "allergens": ["dairy"], "spicy": 0, "cal": (100, 200), "tags": ["hot"]},
            {"name": "Hot Chocolate", "veg": True, "vegan": False, "gf": True, "allergens": ["dairy"], "spicy": 0, "cal": (200, 350), "tags": ["hot", "sweet"]},
            {"name": "Fresh Berry Smoothie", "veg": True, "vegan": True, "gf": True, "allergens": [], "spicy": 0, "cal": (120, 200), "tags": ["fresh"]},
        ],
        "dessert": [
            {"name": "Nutella Crepe", "veg": True, "vegan": False, "gf": False, "allergens": ["gluten", "dairy", "nuts"], "spicy": 0, "cal": (400, 600), "tags": ["sweet"]},
            {"name": "Belgian Waffle", "veg": True, "vegan": False, "gf": False, "allergens": ["gluten", "dairy", "egg"], "spicy": 0, "cal": (350, 550), "tags": ["sweet"]},
            {"name": "Molten Lava Cake", "veg": True, "vegan": False, "gf": False, "allergens": ["gluten", "dairy", "egg"], "spicy": 0, "cal": (400, 600), "tags": ["sweet"]},
        ],
    },
}

# Price ranges (EGP) per category
_PRICE_RANGES: dict[str, tuple[int, int]] = {
    "main": (50, 200),
    "side": (20, 70),
    "drink": (12, 45),
    "dessert": (25, 100),
}

_RESTAURANT_NAME_PREFIXES = [
    "The", "Al", "Abu", "Beit", "Mama", "Khan", "Sultan", "Royal",
    "Golden", "Little", "Grand", "Casa", "Chef", "Uncle", "Fresh",
]
_RESTAURANT_NAME_SUFFIXES = {
    "Egyptian": ["Kitchen", "Grill", "Table", "House"],
    "Italian": ["Trattoria", "Cucina", "Ristorante", "Osteria"],
    "Indian": ["Tandoor", "Spice House", "Kitchen", "Palace"],
    "Sushi": ["Sushi Bar", "Tokyo", "Zen Kitchen", "Roll House"],
    "Burgers": ["Burger Joint", "Grill", "Burger Co.", "Stack House"],
    "Levantine": ["Kitchen", "Grill", "Mezze House", "Table"],
    "Healthy": ["Bowl", "Green Kitchen", "Fit Kitchen", "Nourish"],
    "Desserts": ["Cafe", "Bakery", "Sweet Spot", "Patisserie"],
}

CUISINES = list(_CUISINE_TEMPLATES.keys())


def _make_restaurant_name(rng: random.Random, cuisine: str, idx: int) -> str:
    prefix = rng.choice(_RESTAURANT_NAME_PREFIXES)
    suffix = rng.choice(_RESTAURANT_NAME_SUFFIXES[cuisine])
    return f"{prefix} {suffix} #{idx + 1}"


def _make_dish_id(restaurant_id: str, cat: str, idx: int) -> str:
    return f"{restaurant_id}_{cat}_{idx:02d}"


def generate(
    seed: int = 42,
    num_restaurants: int = 25,
    dishes_per_restaurant: int = 18,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Generate synthetic restaurant + dish data. Returns (restaurants, dishes)."""
    rng = random.Random(seed)

    # Decide category counts per restaurant
    # mains: 8-10, sides: 3-4, drinks: 2-3, desserts: 2-3
    def _pick_counts() -> dict[str, int]:
        m = rng.randint(8, 10)
        s = rng.randint(3, 4)
        dr = rng.randint(2, 3)
        de = rng.randint(2, 3)
        return {"main": m, "side": s, "drink": dr, "dessert": de}

    restaurants: list[dict[str, Any]] = []
    dishes: list[dict[str, Any]] = []

    for r_idx in range(num_restaurants):
        cuisine = CUISINES[r_idx % len(CUISINES)]
        rid = f"rest_{r_idx:03d}"
        price_tier = rng.randint(1, 3)
        rname = _make_restaurant_name(rng, cuisine, r_idx)

        rest = {
            "restaurant_id": rid,
            "name": rname,
            "cuisine": cuisine,
            "price_tier": price_tier,
            "min_order": rng.choice([0, 50, 80, 100]),
            "delivery_fee": rng.choice([0, 10, 15, 20, 25, 30]),
            "avg_delivery_mins": rng.randint(20, 55),
            "open_now": 1,
        }
        restaurants.append(rest)

        counts = _pick_counts()
        templates = _CUISINE_TEMPLATES[cuisine]

        for cat, cnt in counts.items():
            pool = templates[cat]
            # Sample without replacement (or cycle if pool is smaller)
            selected = rng.sample(pool, min(cnt, len(pool)))
            # If we need more, repeat from pool with suffix
            while len(selected) < cnt:
                extra = rng.choice(pool)
                variant = dict(extra)
                variant["name"] = extra["name"] + " Special"
                selected.append(variant)

            for d_idx, tmpl in enumerate(selected):
                price_lo, price_hi = _PRICE_RANGES[cat]
                # Adjust by price tier
                tier_mult = 0.7 + (price_tier - 1) * 0.2
                raw_price = rng.randint(price_lo, price_hi)
                price = max(int(price_lo * 0.6), int(raw_price * tier_mult))

                cal_lo, cal_hi = tmpl["cal"]
                calories = rng.randint(cal_lo, cal_hi)
                popularity = rng.randint(20, 100)

                dish = {
                    "dish_id": _make_dish_id(rid, cat, d_idx),
                    "restaurant_id": rid,
                    "name": tmpl["name"],
                    "category": cat,
                    "price": price,
                    "vegetarian": int(tmpl["veg"]),
                    "vegan": int(tmpl["vegan"]),
                    "gluten_free": int(tmpl["gf"]),
                    "allergens": json.dumps(tmpl["allergens"]),
                    "spicy_level": tmpl["spicy"],
                    "calories": calories,
                    "popularity": popularity,
                    "tags": json.dumps(tmpl["tags"]),
                }

                # Consistency checks
                allergens_list: list[str] = tmpl["allergens"]
                if tmpl["gf"] and "gluten" in allergens_list:
                    raise ValueError(
                        f"Template inconsistency: {tmpl['name']} is gluten_free but has gluten allergen"
                    )
                if tmpl["vegan"] and ("dairy" in allergens_list or "egg" in allergens_list):
                    raise ValueError(
                        f"Template inconsistency: {tmpl['name']} is vegan but has dairy/egg allergen"
                    )

                dishes.append(dish)

    return restaurants, dishes


def write_to_sqlite(
    restaurants: list[dict[str, Any]],
    dishes: list[dict[str, Any]],
    db_path: str | Path,
) -> None:
    """Write generated data to a SQLite database."""
    db_path = Path(db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)

    # Read and execute schema
    sql_path = Path(__file__).resolve().parent.parent / "db" / "models.sql"
    schema_sql = sql_path.read_text()

    conn = sqlite3.connect(str(db_path))
    try:
        conn.executescript(schema_sql)

        conn.executemany(
            """INSERT OR REPLACE INTO restaurants
               (restaurant_id, name, cuisine, price_tier, min_order,
                delivery_fee, avg_delivery_mins, open_now)
               VALUES (:restaurant_id, :name, :cuisine, :price_tier, :min_order,
                       :delivery_fee, :avg_delivery_mins, :open_now)""",
            restaurants,
        )
        conn.executemany(
            """INSERT OR REPLACE INTO dishes
               (dish_id, restaurant_id, name, category, price, vegetarian, vegan,
                gluten_free, allergens, spicy_level, calories, popularity, tags)
               VALUES (:dish_id, :restaurant_id, :name, :category, :price, :vegetarian,
                       :vegan, :gluten_free, :allergens, :spicy_level, :calories,
                       :popularity, :tags)""",
            dishes,
        )
        conn.commit()
    finally:
        conn.close()


def write_jsonl_snapshot(
    restaurants: list[dict[str, Any]],
    dishes: list[dict[str, Any]],
    output_dir: str | Path | None = None,
) -> None:
    """Export data as JSONL for debugging."""
    if output_dir is None:
        output_dir = Path(__file__).resolve().parent / "snapshots"
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    with open(output_dir / "restaurants.jsonl", "w", encoding="utf-8") as f:
        for r in restaurants:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")

    with open(output_dir / "dishes.jsonl", "w", encoding="utf-8") as f:
        for d in dishes:
            f.write(json.dumps(d, ensure_ascii=False) + "\n")


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate synthetic restaurant menu data")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--restaurants", type=int, default=25)
    parser.add_argument("--dishes-per-restaurant", type=int, default=18)
    parser.add_argument("--output", type=str, default="./menu.db")
    args = parser.parse_args()

    restaurants, dishes = generate(
        seed=args.seed,
        num_restaurants=args.restaurants,
        dishes_per_restaurant=args.dishes_per_restaurant,
    )
    write_to_sqlite(restaurants, dishes, args.output)
    write_jsonl_snapshot(restaurants, dishes)

    print(f"Generated {len(restaurants)} restaurants and {len(dishes)} dishes")
    print(f"SQLite DB: {args.output}")
    print(f"JSONL snapshots: basket_reco/data/snapshots/")


if __name__ == "__main__":
    main()
