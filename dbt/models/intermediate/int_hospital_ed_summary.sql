{#-
    One row per hospital: the 7 ER measures side by side.
    OP_18a-d are median time in the ER from arrival to departure (minutes).
    EDV is the ER volume group CMS assigns: low, medium, high, very high.
-#}

with ed as (
    select * from {{ ref('stg_ed__throughput') }}
),

pivoted as (
    select
        ccn,
        max(case when measure_id = 'EDV' and score_available then lower(trim(score_raw)) end)
                                                                    as ed_volume_group,
        max(case when measure_id = 'OP_18a' then reported_value end) as er_minutes_all_patients,
        max(case when measure_id = 'OP_18b' then reported_value end) as er_minutes_discharged,
        max(case when measure_id = 'OP_18c' then reported_value end) as er_minutes_mental_health,
        max(case when measure_id = 'OP_18d' then reported_value end) as er_minutes_transferred,
        max(case when measure_id = 'OP_22' then reported_value end)  as left_before_seen_pct,
        max(case when measure_id = 'OP_23' then reported_value end)  as stroke_scan_within_45_min_pct
    from ed
    group by ccn
)

select * from pivoted
