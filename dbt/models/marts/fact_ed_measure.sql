{#- One row per hospital x ER measure (for that measure's reporting period). -#}

with ed as (
    select * from {{ ref('stg_ed__throughput') }}
),

hospital as (
    select hospital_key, ccn from {{ ref('dim_hospital') }}
),

measure as (
    select measure_key, measure_id from {{ ref('dim_measure') }}
),

period as (
    select period_key, measure_id, start_date, end_date from {{ ref('dim_reporting_period') }}
)

select
    h.hospital_key,
    m.measure_key,
    p.period_key,
    e.ccn,
    e.measure_id,
    e.reported_value,
    e.score_raw,
    e.score_available,
    e.sample_size,
    e.footnote_code
from ed e
inner join hospital h on e.ccn = h.ccn
inner join measure m on e.measure_id = m.measure_id
inner join period p
    on e.measure_id = p.measure_id
   and e.start_date = p.start_date
   and e.end_date = p.end_date
