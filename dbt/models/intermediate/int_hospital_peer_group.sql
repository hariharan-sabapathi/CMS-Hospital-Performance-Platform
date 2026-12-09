{#-
    Assigns every comparable hospital to a peer group of similar hospitals.

    Comparable = has emergency services AND has an ER volume group (EDV).
    Peer group  = hospital type + ER volume group, for example
                  "Acute Care Hospitals · high".
    If that group has fewer than var('peer_group_min_size') hospitals, the
    hospital is compared within its hospital type only.
-#}

with hospital as (
    select ccn, hospital_type, has_emergency_services
    from {{ ref('stg_hospital__attributes') }}
),

ed as (
    select ccn, ed_volume_group
    from {{ ref('int_hospital_ed_summary') }}
),

comparable as (
    select
        h.ccn,
        h.hospital_type,
        e.ed_volume_group
    from hospital h
    inner join ed e on h.ccn = e.ccn
    where h.has_emergency_services
      and e.ed_volume_group is not null
),

sized as (
    select
        ccn,
        hospital_type,
        ed_volume_group,
        hospital_type || ' · ' || ed_volume_group                       as type_and_volume_group,
        count(*) over (partition by hospital_type, ed_volume_group)      as type_and_volume_group_size,
        count(*) over (partition by hospital_type)                       as type_group_size
    from comparable
)

select
    ccn,
    hospital_type,
    ed_volume_group,
    case
        when type_and_volume_group_size >= {{ var('peer_group_min_size') }} then type_and_volume_group
        else hospital_type
    end                                                                  as peer_group,
    case
        when type_and_volume_group_size >= {{ var('peer_group_min_size') }} then type_and_volume_group_size
        else type_group_size
    end                                                                  as peer_group_size,
    type_and_volume_group_size < {{ var('peer_group_min_size') }}        as uses_type_only_fallback
from sized
