import psycopg

from data.demo.reset import clear, counts


def test_clear_empties_both_workflows_and_keeps_real_approvers(clean: str) -> None:
    with psycopg.connect(clean) as conn:
        conn.execute(
            """INSERT INTO ap.invoices (invoice_id, first_seen, status)
               VALUES ('INV-x', '2026-12-21', 'exception')"""
        )
        conn.execute(
            """INSERT INTO late.notes (customer, text, proposed_by, expires)
               VALUES ('A', 'b', 'c', '2027-01-01')"""
        )
        conn.execute("INSERT INTO ap.approvers VALUES ('test-cfo', 'Test CFO', 'cfo', '*')")
        clear(conn)
        assert set(counts(conn).values()) == {0}
        left = conn.execute("SELECT oid FROM ap.approvers ORDER BY oid").fetchall()
    assert ("test-cfo",) not in left and ("oid-ruth",) in left
