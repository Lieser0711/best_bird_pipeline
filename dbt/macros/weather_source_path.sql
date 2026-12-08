{% macro weather_source_paths() %}

    {% set start_date = modules.datetime.date.fromisoformat(
        var("weather_start_date")
    ) %}

    {% set end_date = modules.datetime.date.fromisoformat(
        var("weather_end_date")
    ) %}

    {% if start_date > end_date %}
        {{ exceptions.raise_compiler_error(
            "weather_start_date must not be after weather_end_date"
        ) }}
    {% endif %}

    {% if start_date.day != 1 %}
        {{ exceptions.raise_compiler_error(
            "weather_start_date must be the first day of a month"
        ) }}
    {% endif %}

    {% set next_day = end_date + modules.datetime.timedelta(days=1) %}

    {% if next_day.day != 1 %}
        {{ exceptions.raise_compiler_error(
            "weather_end_date must be the last day of a month"
        ) }}
    {% endif %}

    {% set bucket = env_var("S3_BUCKET_NAME") %}
    {% set prefix = env_var("S3_RAW_PREFIX", "raw") %}

    {% set paths = [] %}

    {% set number_of_months = (
        (end_date.year - start_date.year) * 12
        + end_date.month - start_date.month
        + 1
    ) %}

    {% for offset in range(number_of_months) %}

        {% set month_index = start_date.month - 1 + offset %}
        {% set year = start_date.year + month_index // 12 %}
        {% set month = month_index % 12 + 1 %}

        {% set path = (
            "s3://" ~ bucket ~ "/" ~ prefix
            ~ "/weather/year=" ~ year
            ~ "/month=" ~ ("%02d" | format(month))
            ~ "/*.parquet"
        ) %}

        {% do paths.append("'" ~ path ~ "'") %}

    {% endfor %}

    {{ return("[" ~ paths | join(", ") ~ "]") }}

{% endmacro %}