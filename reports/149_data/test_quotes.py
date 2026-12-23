import unittest
from quotes import summarize


def event(t, unit='A', price=None, ask=0.99):
    return dict(t=t, unit=unit, key='same', ask=0.99, verified_ask=ask,
                type='lock_miss' if price is None else 'lock_entry', shares=5, price=price)


class Quotes(unittest.TestCase):
    def test_retries(self):
        r = summarize([event(5, price=.99), event(2), event(3), event(1, 'B')])
        self.assertEqual(r['counts']['markets_with_miss'], 2)
        self.assertEqual(r['counts']['markets_filled_later'], 1)
        self.assertEqual(r['medians']['first_miss_to_fill_s'], 3)
        self.assertEqual(r['counts']['equal'], 1)

    def test_no_future_fill(self):
        r = summarize([event(1, price=.99, ask=None), event(3)])
        self.assertEqual(r['counts']['unverified_fill'], 1)
        self.assertNotIn('markets_filled_later', r['counts'])
        self.assertNotIn('equal', r['counts'])

    def test_compare_to_last_quote(self):
        r = summarize([event(3, price=.994, ask=.992), event(4, price=.98)])
        self.assertEqual(r['amounts']['above_quote_usd'], '0.010')
        self.assertEqual(r['amounts']['below_quote_usd'], '0.05')
        self.assertEqual(r['counts']['quote_changed'], 1)


if __name__ == '__main__':
    unittest.main()
