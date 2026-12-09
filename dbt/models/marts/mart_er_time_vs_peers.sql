
{#-
    Answers: "How much faster could each hospital be if it matched similar hospitals?"

    One row per comparable hospital per measure (OP_18a-d and OP_22),
    for hospitals with a reported value.

    Peer median excludes the hospital being evaluated (leave-one-out).

    gap_vs_peers = hospital value - median of other hospitals in its peer group
    positive = slower / worse than similar hospitals.

    minutes_faster_if_matched_peers = positive gap for minute measures,
    otherwise 0. NULL for OP_22.
-#}

with measure_values as (
    select
        f.ccn,
        f.measure_id,
        f.reported_value as hospital_value
    from {{ ref('stg_ed__throughput') }} f
    where f.measure_id in ('OP_18a', 'OP_18b', 'OP_18c', 'OP_18d', 'OP_22')
      and f.reported_value is not null
),

compared as (
    select
        v.ccn,
        v.measure_id,
        v.hospital_value,
        p.hospital_type,
        p.ed_volume_group,
        p.peer_group,
        p.peer_group_size,
        p.uses_type_only_fallback
    from measure_values v
    inner join {{ ref('int_hospital_peer_group') }} p
        on v.ccn = p.ccn
),

peer_medians as (
    select
        target.ccn as target_ccn,
        target.measure_id,
        median(peer.hospital_value) as peer_median,
        count(peer.hospital_value) as peers_with_value
    from compared target
    left join compared peer
        on target.peer_group = peer.peer_group
       and target.measure_id = peer.measure_id
       and target.ccn <> peer.ccn
    group by
        target.ccn,
        target.measure_id
),

hospital as (
    select
        hospital_key,
        ccn,
        hospital_name,
        state,
        hospital_ownership
    from {{ ref('dim_hospital') }}
),

measure as (
    select
        measure_key,
        measure_id,
        short_name,
        unit
    from {{ ref('dim_measure') }}
)

select
    h.hospital_key,
    m.measure_key,
    c.ccn,
    h.hospital_name,
    h.state,
    c.hospital_type,
    h.hospital_ownership,
    c.ed_volume_group,
    c.peer_group,
    c.peer_group_size,
    c.uses_type_only_fallback,
    c.measure_id,
    m.short_name as measure_short_name,
    m.unit,
    c.hospital_value,
    pm.peer_median,
    pm.peers_with_value,
    c.hospital_value - pm.peer_median as gap_vs_peers,
    case
        when m.unit = 'minutes'
            then greatest(c.hospital_value - pm.peer_median, 0)
    end as minutes_faster_if_matched_peers,
    c.hospital_value > pm.peer_median as is_slower_than_peers,
    rank() over (
        partition by c.peer_group, c.measure_id
        order by c.hospital_value
    ) as rank_in_peer_group
from compared c
inner join peer_medians pm
    on c.ccn = pm.target_ccn
   and c.measure_id = pm.measure_id
inner join hospital h
    on c.ccn = h.ccn
inner join measure m
    on c.measure_id = m.measure_id
