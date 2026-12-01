{% macro gbif_source_paths() %}

    {% set start_date = modules.datetime.date.fromisoformat(
        var('gbif_start_date')
    ) %}

    {% set end_date = modules.datetime.date.fromisoformat(
        var('gbif_end_date')
    ) %}

    {% if start_date > end_date %}

        {{ exceptions.raise_compiler_error(
            "GBIF start date must not exceed end date."
        ) }}

    {% endif %}

    {% set bucket = env_var('S3_BUCKET_NAME') %}

    {% set prefix = env_var(
        'S3_RAW_PREFIX',
        'raw'
    ) %}

    {% set paths = [] %}

    {% for offset in range(
        (end_date - start_date).days + 1
    ) %}

        {% set current_date = start_date
            + modules.datetime.timedelta(days=offset)
        %}

        {% set path =
            's3://' ~ bucket
            ~ '/' ~ prefix
            ~ '/gbif/year='
            ~ current_date.strftime('%Y')
            ~ '/month='
            ~ current_date.strftime('%m')
            ~ '/'
            ~ current_date.isoformat()
            ~ '.parquet'
        %}

        {% do paths.append("'" ~ path ~ "'") %}

    {% endfor %}

    {{ return(
        '[' ~ paths | join(', ') ~ ']'
    ) }}

{% endmacro %}