-- Grain: one row per order that has at least one review.
-- Business rule v1: the latest answered review is the order-level review; keep the
-- original review count, mean score and conflict flag for sensitivity analysis.
with scored as (
    select
        review_id,
        order_id,
        review_score,
        review_created_at,
        review_answered_at,
        count(*) over (partition by order_id)                                     as review_count,
        avg(cast(review_score as double)) over (partition by order_id)           as average_review_score,
        case
            when max(review_score) over (partition by order_id)
                 > min(review_score) over (partition by order_id) then true
            else false
        end                                                                       as has_conflicting_review_scores,
        row_number() over (
            partition by order_id
            order by review_answered_at desc nulls last,
                     review_created_at desc nulls last,
                     review_id desc
        )                                                                         as review_rank
    from {{ ref('stg_order_reviews') }}
)
select
    order_id,
    review_id                                  as latest_review_id,
    cast(review_score as integer)              as latest_review_score,
    cast(review_count as integer)              as review_count,
    average_review_score,
    has_conflicting_review_scores,
    review_created_at                          as latest_review_created_at,
    review_answered_at                         as latest_review_answered_at
from scored
where review_rank = 1
