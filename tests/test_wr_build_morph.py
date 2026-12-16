import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import wr_build_morph as bm


class TestBuildMorphUpgrades(unittest.TestCase):
    def test_prefix_assimilation_forms(self):
        self.assertIn('attract', bm.prefix_forms('ad', 'tract'))
        self.assertIn('acquit', bm.prefix_forms('ad', 'quit'))
        self.assertIn('illegal', bm.prefix_forms('in', 'legal'))
        self.assertIn('irresponsible', bm.prefix_forms('in', 'responsible'))
        self.assertIn('collect', bm.prefix_forms('con', 'lect'))
        self.assertIn('support', bm.prefix_forms('sub', 'port'))
        self.assertEqual(bm.try_derivation('attract', ['ad'], ['tract'], []), ('tract', ['ad'], []))

    def test_latin_stem_alternations(self):
        self.assertIn('decision', bm.suffix_forms('decide', 'ion'))
        self.assertIn('persuasive', bm.suffix_forms('persuade', 'ive'))
        self.assertIn('production', bm.suffix_forms('produce', 'ion'))
        self.assertIn('conception', bm.suffix_forms('conceive', 'ion'))
        self.assertIn('permission', bm.suffix_forms('permit', 'ion'))
        self.assertIn('description', bm.suffix_forms('describe', 'ion'))
        self.assertIn('conclusion', bm.suffix_forms('conclude', 'ion'))
        # Must keep rejecting bogus etymological-only pairs
        self.assertNotIn('island', bm.suffix_forms('ey', 'land'))
        self.assertIsNone(bm.try_derivation('island', [], ['ey'], ['land']))

    def test_expand_with_tree_preserves_order(self):
        raw = {
            'react': {'kind': 'derivation', 'prefix': 're', 'roots': ['act'], 'suffixes': []},
            'reaction': {'kind': 'derivation', 'prefix': None, 'roots': ['react'], 'suffixes': ['ion']},
            'reactionary': {'kind': 'derivation', 'prefix': None, 'roots': ['reaction'], 'suffixes': ['ary']},
            'lockable': {'kind': 'derivation', 'prefix': None, 'roots': ['lock'], 'suffixes': ['able']},
            'unlockable': {'kind': 'derivation', 'prefix': 'un', 'roots': ['lockable'], 'suffixes': []},
        }
        r = bm.expand_with_tree('reactionary', raw)
        self.assertEqual(r['ops'], [('p', 're'), ('s', 'ion'), ('s', 'ary')])
        self.assertEqual(r['tree'], '[[[re- + act] + -ion] + -ary]')

        u = bm.expand_with_tree('unlockable', raw)
        self.assertEqual(u['ops'], [('s', 'able'), ('p', 'un')])
        self.assertEqual(u['tree'], '[un- + [lock + -able]]')

        raw_b = dict(raw)
        raw_b['table'] = {'kind': 'derivation', 'prefix': None, 'roots': ['table'], 'suffixes': []}
        raw_b['unlocktable'] = {'kind': 'compound', 'prefix': None, 'roots': ['unlockable', 'table'], 'suffixes': []}
        c = bm.expand_with_tree('unlocktable', raw_b)
        self.assertEqual(c['ops'], [('s', 'able'), ('p', 'un')])
        self.assertEqual(c['prefix'], 'un')
        self.assertEqual(c['tree'], '([un- + [lock + -able]] + table)')

        raw_p = dict(raw_b)
        raw_p['nonrenewable'] = {'kind': 'derivation', 'prefix': 'non', 'roots': ['unlockable'], 'suffixes': []}
        p = bm.expand_with_tree('nonrenewable', raw_p)
        self.assertEqual(p['prefix'], 'non-un')
        self.assertEqual(p['tree'], '[non- + [un- + [lock + -able]]]')


if __name__ == '__main__':
    unittest.main()
