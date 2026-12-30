from unittest import TestCase
from unittest.mock import patch

from atlas.assistant import ask
from atlas.engine import project


def analyze(**files):
    return project([{"path": path, "text": text} for path, text in files.items()], review_only=True)


class ReviewTests(TestCase):
    def test_js_query_scope_is_inline_handler_only(self):
        sites = analyze(
            **{
                "routes.js": """app.get('/one', async (req,res)=>{
          db.query('SELECT 1')
          function nested(){ db.query('SELECT 2') }
        })
        router.get('/two', handler)"""
            }
        )["sites"]
        self.assertEqual(sites[0]["scope"], sites[1]["scope"])
        self.assertNotEqual(sites[0]["scope"], sites[2]["scope"])
        self.assertIsNone(sites[3]["scope"])

    def test_request_sites_only_from_code(self):
        sites = analyze(
            **{
                "ui.ts": """
// fetch('/nope')
const text = "axios.get('/nope')"
fetch('/account', {method: 'POST'})
fetch(url, options)
axios.get(`/item/${id}`)
router.delete('/account', handler)
"""
            }
        )["sites"]
        self.assertEqual(
            [(s["kind"], s["value"], s["method"]) for s in sites],
            [
                ("request", "/account", "POST"),
                ("request", None, "?"),
                ("request", None, "GET"),
                ("route", "/account", "DELETE"),
            ],
        )

    def test_queries_use_lexical_scope(self):
        sites = analyze(
            **{
                "routes.py": """
@app.route('/one',methods=['GET','POST'])
def load():
    db.execute("SELECT * FROM t")
    db.execute(query)
    def nested():
        db.execute("UPDATE t SET name = ?")
requests.get("https://other/one")
"""
            }
        )["sites"]
        self.assertEqual([s["method"] for s in sites[:2]], ["GET", "POST"])
        self.assertEqual(sites[0]["scope"], sites[2]["scope"])
        self.assertNotEqual(sites[0]["scope"], sites[3]["scope"])
        self.assertEqual(len(sites), 5)

    def test_structural_copies(self):
        pairs = analyze(
            **{
                "a.py": "def a(x):\n v=x*5\n return max(v,0)\n",
                "b.py": "def b(y):\n w=y*5\n return max(w,0)\n",
                "c.py": "def c(z):\n w=z*9\n return max(w,0)\n",
                "f.js": "function sum(a,b){const x=a+b;return Math.max(x,0)}\nfunction total(a,d){const z=a+d;return Math.max(z,0)}",
            }
        )["duplicates"]
        self.assertEqual([[n["label"] for n in g] for g in pairs], [["a", "b"], ["sum", "total"]])

    def test_model_selection_and_limits(self):
        inventory = {
            "models": [
                {"name": "local", "size": 300},
                {"name": "remote:cloud", "size": 500},
                {"name": "alias", "size": 800, "remote_host": "example"},
            ]
        }
        with patch("atlas.assistant.local_api", return_value=inventory) as api:
            self.assertEqual(ask({}), {"models": ["local"]})
            with self.assertRaises(ValueError):
                ask({"model": "alias", "question": "hello"})
            self.assertTrue(all(call.args[0] == "/api/tags" for call in api.call_args_list))
        with patch(
            "atlas.assistant.local_api", side_effect=[inventory, {"message": {"content": "ok"}}]
        ) as api:
            self.assertEqual(
                ask({"model": "local", "question": "what", "context": "x" * 21000}),
                {"answer": "ok"},
            )
            self.assertLess(len(api.call_args.args[1]["messages"][1]["content"]), 14100)
