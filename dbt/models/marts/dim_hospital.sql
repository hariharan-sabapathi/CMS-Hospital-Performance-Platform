{#-
    One row per hospital ID found in either dataset. Hospitals are never
    dropped: coverage flags show which data each hospital has, and
    in_peer_comparison shows whether it is compared with similar hospitals.
    overall_rating is shown for reference only. It is not used in any
    comparison, because the CMS star rating already includes some ER
    timeliness measures.
-#}

with info as (
    select * from {{ ref('stg_hospital__attributes') }}
),

ed_hospitals as (
    select distinct ccn from {{ ref('stg_ed__throughput') }}
),

ed_summary as (
    select ccn, ed_volume_group from {{ ref('int_hospital_ed_summary') }}
),

peer as (
    select ccn, peer_group, peer_group_size, uses_type_only_fallback
    from {{ ref('int_hospital_peer_group') }}
),

all_ccns as (
    select ccn from info
    union
    select ccn from ed_hospitals
)

select
    {{ dbt_utils.generate_surrogate_key(['a.ccn']) }}  as hospital_key,
    a.ccn,
    i.hospital_name,
    i.address,
    i.city,
    i.state,
    i.zip_code,
    i.county,
    i.hospital_type,
    i.hospital_ownership,
    i.has_emergency_services,
    i.overall_rating,
    s.ed_volume_group,
    p.peer_group,
    p.peer_group_size,
    coalesce(p.uses_type_only_fallback, false)         as uses_type_only_fallback,
    i.ccn is not null                                  as in_hospital_info,
    e.ccn is not null                                  as has_ed_data,
    p.ccn is not null                                  as in_peer_comparison
from all_ccns a
left join info i on a.ccn = i.ccn
left join ed_hospitals e on a.ccn = e.ccn
left join ed_summary s on a.ccn = s.ccn
left join peer p on a.ccn = p.ccn
