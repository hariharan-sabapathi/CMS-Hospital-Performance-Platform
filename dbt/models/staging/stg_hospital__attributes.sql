{#-
    Hospital General Information: one row per hospital.
    Hospital IDs (CCNs) are text in RAW and padded to 6 characters here,
    so an ID such as 010001 matches across both datasets.
-#}

with source as (
    select * from {{ source('raw', 'CMS_HOSPITAL_INFO') }}
),

renamed as (
    select
        lpad(trim(facility_id), 6, '0')                    as ccn,
        trim(facility_name)                                as hospital_name,
        trim(address)                                      as address,
        trim(city)                                         as city,
        upper(trim(state))                                 as state,
        trim(zip_code)                                     as zip_code,
        trim(county)                                       as county,
        trim(hospital_type)                                as hospital_type,
        trim(hospital_ownership)                           as hospital_ownership,
        coalesce(upper(trim(emergency_services)) = 'YES', false) as has_emergency_services,
        -- "Not Available" becomes NULL
        try_cast(trim(hospital_overall_rating) as integer) as overall_rating
    from source
)

select * from renamed
