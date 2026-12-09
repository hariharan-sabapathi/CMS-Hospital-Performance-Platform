{#-
    Answers: "Where are ER times longest?"
    One row per state per measure, over the hospitals compared in
    mart_er_time_vs_peers.
-#}

with compared as (
    select * from {{ ref('mart_er_time_vs_peers') }}
)

select
    state,
    measure_id,
    measure_short_name,
    unit,
    count(*)                                                        as hospitals_compared,
    median(hospital_value)                                          as median_value,
    percentile_cont(0.25) within group (order by hospital_value)    as p25_value,
    percentile_cont(0.75) within group (order by hospital_value)    as p75_value,
    median(gap_vs_peers)                                            as median_gap_vs_peers,
    round(100.0 * sum(case when is_slower_than_peers then 1 else 0 end) / count(*), 1)
                                                                    as pct_slower_than_peers
from compared
group by state, measure_id, measure_short_name, unit
