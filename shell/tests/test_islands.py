import unittest

from zoomies_shell import islands

DEFAULTS = {
    "net.sourceforge.extremetuxracer": ("Game;ArcadeGame;", "race"),
    "neverball": ("Game;", "puzzles"),
    "neverputt": ("Game;", "puzzles"),
    "org.kde.gcompris": ("Education;Game;KidsGame;", "learn"),
    "org.kde.kblocks": ("Qt;KDE;Game;ArcadeGame;", "arcade"),
    "org.kde.kbreakout": ("Qt;KDE;Game;ArcadeGame;", "arcade"),
    "org.kde.klickety": ("Qt;KDE;Game;StrategyGame;", "puzzles"),
    "org.kde.knetwalk": ("Qt;KDE;Game;StrategyGame;", "puzzles"),
    "org.turbowarp.TurboWarp": ("Development;Graphics;", "create"),
    "pinball": ("Game;", "arcade"),
    "pingus": ("Game;LogicGame;", "puzzles"),
    "supertux2": ("Game;ArcadeGame;", "arcade"),
    "supertuxkart": ("Game;ArcadeGame;", "race"),
    "tuxpaint": ("Education;Art;Graphics;2DGraphics;Game;KidsGame;", "create"),
}


class Grouping(unittest.TestCase):
    def test_the_games_we_ship(self):
        for game, (categories, island) in DEFAULTS.items():
            with self.subTest(game):
                self.assertEqual(islands.island_of(game, categories), island)

    def test_a_game_that_says_nothing_still_has_an_island(self):
        self.assertEqual(islands.island_of("mystery", None), "more")
        self.assertEqual(islands.island_of("mystery", "Game;"), "more")

    def test_no_game_is_lost_and_islands_keep_their_order(self):
        rows = [(game, categories, game) for game, (categories, _) in DEFAULTS.items()]
        grouped = islands.group(rows + [("mystery", "Game;", "mystery")])
        self.assertEqual(list(grouped), list(islands.ISLANDS))
        self.assertEqual(sorted(sum(grouped.values(), [])), sorted([*DEFAULTS, "mystery"]))

    def test_few_islands_mean_plain_tiles(self):
        self.assertEqual(islands.group([]), {})
        self.assertEqual(islands.group([("pinball", "", 1), ("pingus", "LogicGame", 2)]), {})


class Layout(unittest.TestCase):
    # The map's room on 1024x768, 1366x768, 1280x1024 and 1920x1080 screens.
    SIZES = [(952, 500), (1294, 500), (1208, 756), (1848, 812)]

    def test_islands_stay_inside_and_apart(self):
        for width, height in self.SIZES:
            for count in range(islands.FEWEST, len(islands.ISLANDS) + 1):
                with self.subTest(size=(width, height), count=count):
                    unit, places = islands.layout(count, width, height)
                    self.assertEqual(len(places), count)
                    half = islands.SIDE / 2 * unit
                    for x, y in places:
                        self.assertGreaterEqual(round(x - half, 6), 0)
                        self.assertLessEqual(round(x + half, 6), width)
                        self.assertGreaterEqual(round(y - half, 6), 0)
                        self.assertLessEqual(round(y + half, 6), height)
                    for index, (x, y) in enumerate(places):
                        for other_x, other_y in places[index + 1 :]:
                            apart = max(abs(x - other_x), abs(y - other_y))
                            self.assertGreaterEqual(round(apart, 6), round(2 * half, 6))


class Mouse(unittest.TestCase):
    def setUp(self):
        self.mouse = islands.Mouse()
        self.mouse.moved(500, 300)

    def test_one_that_shakes_leaves_the_keys_alone(self):
        self.mouse.rest()
        for _ in range(100):
            self.assertFalse(self.mouse.moved(485, 292))
            self.assertFalse(self.mouse.moved(500, 300))

    def test_one_that_goes_somewhere_picks(self):
        self.mouse.rest()
        # Slowly, so that no single step is far.
        picks = [self.mouse.moved(500 + 5 * step, 300) for step in range(1, 13)]
        self.assertEqual(picks, [False] * 7 + [True] * 5)

    def test_an_awake_one_picks_at_the_smallest_move(self):
        self.mouse.moved(600, 300)
        self.assertTrue(self.mouse.moved(601, 300))
        self.assertFalse(self.mouse.moved(601, 300))

    def test_the_keys_put_it_back_to_rest(self):
        self.mouse.moved(600, 300)
        self.mouse.rest()
        self.assertFalse(self.mouse.moved(610, 300))

    def test_one_that_shakes_back_onto_the_map_leaves_the_keys_alone(self):
        self.mouse.moved(100, 300)
        self.mouse.away()
        self.mouse.rest()
        for _ in range(3):
            self.assertFalse(self.mouse.moved(500, 300))
            self.mouse.away()

    def test_an_awake_one_that_comes_back_picks_again(self):
        self.mouse.moved(600, 300)
        self.mouse.away()
        self.assertFalse(self.mouse.moved(100, 300))
        self.assertTrue(self.mouse.moved(102, 300))

    def test_the_first_report_never_picks(self):
        for prepare in (lambda mouse: None, islands.Mouse.rest):
            mouse = islands.Mouse()
            prepare(mouse)
            self.assertFalse(mouse.moved(900, 700))
            self.assertFalse(mouse.moved(915, 708))


class Flight(unittest.TestCase):
    def test_it_starts_and_lands_level(self):
        for end in ((900, 200), (100, 700)):
            for t, place in ((0, (300, 400)), (1, end)):
                x, y, lean = islands.flight((300, 400), end, 1.0, t)
                self.assertAlmostEqual(x, place[0])
                self.assertAlmostEqual(y, place[1])
                self.assertAlmostEqual(lean, 0)

    def test_it_goes_over(self):
        _x, y, _lean = islands.flight((300, 400), (900, 400), 1.0, 0.5)
        self.assertLess(y, 300)

    def test_a_long_way_does_not_take_forever(self):
        self.assertLessEqual(islands.flight_seconds((0, 0), (9000, 0), 1.0), 1.4)


if __name__ == "__main__":
    unittest.main()
