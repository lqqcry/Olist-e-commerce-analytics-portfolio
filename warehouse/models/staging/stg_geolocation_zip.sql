-- One row per zip prefix. Median coordinates collapse duplicate geo rows before any join.
select
    cast(geolocation_zip_code_prefix as varchar)          as zip_code_prefix,
    median(cast(geolocation_lat as double))               as latitude_median,
    median(cast(geolocation_lng as double))               as longitude_median,
    count(*)                                              as raw_geo_rows,
    count(distinct cast(geolocation_lat as double))       as distinct_latitude_values
from {{ source('raw', 'geolocation') }}
group by geolocation_zip_code_prefix
