-- Gold, private: one identity for the lead buyer of every notice (build plan 2.5, DR-76).
-- A buyer gives its NIP (tax number) in one notice and its REGON (statistical number) in
-- another, and names itself in several ways, so neither the identifier text nor the name
-- identifies it. The parsers read the NIP and REGON from the identifier text, checking
-- their check digits (records.polish_ids); here each notice's lead buyer gets:
--   buyer_id     NIP <number>: the NIP its name and city carry in at least 75% of the
--                notices that give one (a minority NIP, its parent body's, a typo that
--                passes the check digit or another body's pasted in, joins it), else the
--                NIP the notice gives. A notice with only a REGON takes the one NIP that
--                every notice giving that REGON comes to, under any name, or else its own
--                name and city's NIP; else REGON <number>. A notice with neither number
--                takes its name and city's NIP, or their one REGON where they carry no
--                NIP; else name <name>, <city>. Names and cities are compared in lower
--                case with Polish letters folded.
--   buyer_label  the name it uses most often (the latest on a tie), with its city added when
--                another buyer_id has the same name, and the ID too when one in the same
--                city has it; the ID alone when its notices give no name. So a label is
--                one buyer.
-- A name and city with no NIP at 75% link nothing: they may be several buyers, and their
-- labels show the NIP. The parser has already dropped a NIP that is the review body's.
CREATE OR REFRESH PRIVATE MATERIALIZED VIEW buyer_identities
COMMENT 'The lead buyer of every notice as one organisation: buyer_id and buyer_label'
AS WITH buyers AS (
  SELECT
    b.publication_number,
    n.publication_date,
    b.name,
    b.city,
    b.nip,
    b.regon,
    nullif(regexp_replace(translate(lower(trim(b.name)), 'ąćęłńóśźż', 'acelnoszz'), '\\s+', ' '), '')
      AS name_key,
    nullif(regexp_replace(translate(lower(trim(b.city)), 'ąćęłńóśźż', 'acelnoszz'), '\\s+', ' '), '')
      AS city_key
  FROM ${silver_catalog}.tenders.buyers AS b
  JOIN ${silver_catalog}.tenders.notices AS n ON n.publication_number = b.publication_number
  WHERE b.position = 0
),
-- The NIP one name in one city carries: the one in at least 75% of its notices with a NIP.
place_nips AS (
  SELECT name_key, city_key, max_by(nip, n) AS nip, max(n) / sum(n) AS share
  FROM (
    SELECT name_key, city_key, nip, count(*) AS n
    FROM buyers
    WHERE name_key IS NOT NULL AND nip IS NOT NULL
    GROUP BY name_key, city_key, nip
  )
  GROUP BY name_key, city_key
),
-- What one name in one city carries: that NIP, or with no NIP at all its one REGON.
places AS (
  SELECT
    p.name_key,
    p.city_key,
    CASE WHEN n.share >= 0.75 THEN n.nip END AS nip,
    CASE WHEN n.nip IS NULL AND p.regons = 1 THEN p.regon END AS regon
  FROM (
    SELECT name_key, city_key, count(DISTINCT regon) AS regons, min(regon) AS regon
    FROM buyers
    WHERE name_key IS NOT NULL
    GROUP BY name_key, city_key
  ) AS p
  LEFT JOIN place_nips AS n ON n.name_key = p.name_key AND n.city_key <=> p.city_key
),
-- Each notice's own NIP: its name and city's, else the one it gives.
placed AS (
  SELECT
    u.*,
    CASE WHEN u.nip IS NOT NULL THEN coalesce(p.nip, u.nip) ELSE p.nip END AS own_nip,
    p.regon AS place_regon
  FROM buyers AS u
  LEFT JOIN places AS p ON p.name_key = u.name_key AND p.city_key <=> u.city_key
),
-- The NIP a REGON belongs to: the one NIP every notice giving it comes to, under any name.
regon_nips AS (
  SELECT regon, min(own_nip) AS nip
  FROM placed
  WHERE regon IS NOT NULL AND own_nip IS NOT NULL
  GROUP BY regon
  HAVING count(DISTINCT own_nip) = 1
),
resolved AS (
  SELECT
    u.publication_number,
    u.publication_date,
    u.name,
    u.city,
    CASE
      WHEN u.nip IS NOT NULL THEN concat('NIP ', u.own_nip)
      WHEN u.regon IS NOT NULL THEN coalesce(
        concat('NIP ', coalesce(r.nip, u.own_nip)),
        concat('REGON ', u.regon)
      )
      WHEN u.name_key IS NOT NULL THEN coalesce(
        concat('NIP ', coalesce(u.own_nip, pr.nip)),
        concat('REGON ', u.place_regon),
        concat('name ', u.name_key, coalesce(concat(', ', u.city_key), ''))
      )
    END AS buyer_id
  FROM placed AS u
  LEFT JOIN regon_nips AS r ON r.regon = u.regon
  LEFT JOIN regon_nips AS pr ON pr.regon = u.place_regon
),
names AS (
  SELECT buyer_id, max_by(name, struct(n, last_seen)) AS name
  FROM (
    SELECT buyer_id, name, count(*) AS n, max(publication_date) AS last_seen
    FROM resolved
    WHERE buyer_id IS NOT NULL AND name IS NOT NULL
    GROUP BY buyer_id, name
  )
  GROUP BY buyer_id
),
cities AS (
  SELECT buyer_id, max_by(city, struct(n, last_seen)) AS city
  FROM (
    SELECT buyer_id, city, count(*) AS n, max(publication_date) AS last_seen
    FROM resolved
    WHERE buyer_id IS NOT NULL AND city IS NOT NULL
    GROUP BY buyer_id, city
  )
  GROUP BY buyer_id
),
labelled AS (
  SELECT
    n.buyer_id,
    n.name,
    c.city,
    count(*) OVER (PARTITION BY regexp_replace(lower(trim(n.name)), '\\s+', ' ')) AS same_name,
    count(*) OVER (
      PARTITION BY regexp_replace(lower(trim(n.name)), '\\s+', ' '), lower(trim(c.city))
    ) AS same_name_city
  FROM names AS n
  LEFT JOIN cities AS c ON c.buyer_id = n.buyer_id
)
SELECT
  r.publication_number,
  r.buyer_id,
  CASE
    WHEN l.name IS NULL THEN r.buyer_id
    WHEN l.same_name = 1 THEN l.name
    WHEN l.same_name_city = 1 AND l.city IS NOT NULL THEN concat(l.name, ' (', l.city, ')')
    ELSE concat(l.name, ' (', concat_ws(', ', l.city, r.buyer_id), ')')
  END AS buyer_label
FROM resolved AS r
LEFT JOIN labelled AS l ON l.buyer_id = r.buyer_id;
