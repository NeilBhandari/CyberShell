-- Return only unsettled entries, in ascending ID order.
SELECT id FROM entries
WHERE settled_at = NULL
ORDER BY id;
