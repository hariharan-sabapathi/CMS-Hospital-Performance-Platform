{#-
    Answers: "Which kinds of hospitals have the longest ER times?"
    The same summary at three breakdowns, told apart by the `breakdown`
    column (filter on it in Power BI):
      'hospital type'                 one row per type and measure
      'hospital type + ER volume'     adds the ER volume group
      'hospital type + ownership'     adds the ownership
    'All' marks a column that is not part of that breakdown.
-#}

with compared as (
    select * from {{ ref('mart_er_time_vs_peers') }}
),

by_type as (
    select
        'hospital type'                                                 as breakdown,
        hospital_type,
        'All'                                                           as ed_volume_group,
        'All'                                                           as hospital_ownership,
        measure_id,
        measure_short_name,
        unit,
        count(*)                                                        as hospitals_compared,
        median(hospital_value)                                          as median_value,
        percentile_cont(0.25) within group (order by hospital_value)    as p25_value,
        percentile_cont(0.75) within group (order by hospital_value)    as p75_value
    from compared
    group by hospital_type, measure_id, measure_short_name, unit
),

by_type_and_volume as (
    select
        'hospital type + ER volume',
        hospital_type,
        ed_volume_group,
        'All',
        measure_id,
        measure_short_name,
        unit,
        count(*),
        median(hospital_value),
        percentile_cont(0.25) within group (order by hospital_value),
        percentile_cont(0.75) within group (order by hospital_value)
    from compared
    group by hospital_type, ed_volume_group, measure_id, measure_short_name, unit
),

by_type_and_ownership as (
    select
        'hospital type + ownership',
        hospital_type,
        'All',
        hospital_ownership,
        measure_id,
        measure_short_name,
        unit,
        count(*),
        median(hospital_value),
        percentile_cont(0.25) within group (order by hospital_value),
        percentile_cont(0.75) within group (order by hospital_value)
    from compared
    group by hospital_type, hospital_ownership, measure_id, measure_short_name, unit
)

select * from by_type
union all
select * from by_type_and_volume
union all
select * from by_type_and_ownership
