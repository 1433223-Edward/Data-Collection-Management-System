# Schema v1 · SQLite 字段清单

由 scripts/release.py 在独立内存库生成。带 * 为主键成员。

## applications

|字段|类型|非空约束|默认值|
|---|---|---|---|
|`user_id` *|INTEGER|—|—|
|`contact` |TEXT|—|—|
|`school` |TEXT|—|—|
|`availability` |TEXT|—|—|
|`flex` |INTEGER|—|—|
|`period` |TEXT|—|—|
|`extra` |TEXT|—|—|
|`note` |TEXT|—|—|

## asset_movements

|字段|类型|非空约束|默认值|
|---|---|---|---|
|`id` *|INTEGER|—|—|
|`site_id` |INTEGER|是|—|
|`asset_id` |INTEGER|是|—|
|`actor` |INTEGER|—|—|
|`created_at` |TEXT|是|—|
|`device_id` |INTEGER|—|—|
|`status` |TEXT|是|—|
|`location` |TEXT|是|—|
|`keeper` |TEXT|是|—|
|`action` |TEXT|是|—|
|`reason` |TEXT|是|—|
|`change` |INTEGER|是|—|

## assets

|字段|类型|非空约束|默认值|
|---|---|---|---|
|`id` *|INTEGER|—|—|
|`site_id` |INTEGER|是|—|
|`name` |TEXT|是|—|
|`serial` |TEXT|是|—|
|`category` |TEXT|是|—|
|`batch` |TEXT|是|—|
|`side` |TEXT|是|—|
|`device_id` |INTEGER|—|—|
|`status` |TEXT|是|—|
|`location` |TEXT|是|—|
|`keeper` |TEXT|是|—|
|`received` |TEXT|是|—|
|`notes` |TEXT|是|—|
|`hours` |REAL|是|0|
|`faults` |INTEGER|是|0|

## attempts

|字段|类型|非空约束|默认值|
|---|---|---|---|
|`ip` |TEXT|—|—|
|`stamp` |INTEGER|—|—|

## attendance

|字段|类型|非空约束|默认值|
|---|---|---|---|
|`id` *|INTEGER|—|—|
|`site_id` |INTEGER|—|—|
|`user_id` |INTEGER|—|—|
|`day` |TEXT|是|—|
|`start` |INTEGER|是|—|
|`end` |INTEGER|是|—|
|`shift_id` |INTEGER|—|—|
|`actor` |INTEGER|—|—|
|`stamp` |TEXT|—|—|

## audit

|字段|类型|非空约束|默认值|
|---|---|---|---|
|`id` *|INTEGER|—|—|
|`site_id` |INTEGER|—|—|
|`user_id` |INTEGER|—|—|
|`stamp` |TEXT|—|—|
|`action` |TEXT|—|—|
|`object` |TEXT|—|—|

## availability

|字段|类型|非空约束|默认值|
|---|---|---|---|
|`id` *|INTEGER|—|—|
|`site_id` |INTEGER|—|—|
|`user_id` |INTEGER|—|—|
|`day` |TEXT|是|—|
|`start` |INTEGER|是|—|
|`end` |INTEGER|是|—|
|`temporary` |INTEGER|—|0|
|`preferred` |INTEGER|—|0|
|`double_ok` |INTEGER|—|0|

## courses

|字段|类型|非空约束|默认值|
|---|---|---|---|
|`id` *|INTEGER|—|—|
|`site_id` |INTEGER|—|—|
|`position` |INTEGER|—|—|
|`title` |TEXT|—|—|
|`body` |TEXT|—|—|
|`media` |TEXT|—|—|
|`subtitle` |TEXT|—|—|
|`attachment` |TEXT|—|—|
|`public` |INTEGER|—|—|
|`version` |INTEGER|—|—|
|`active` |INTEGER|—|—|

## device_changes

|字段|类型|非空约束|默认值|
|---|---|---|---|
|`id` *|INTEGER|—|—|
|`site_id` |INTEGER|是|—|
|`scene` |TEXT|是|—|
|`device` |TEXT|是|—|
|`label` |TEXT|是|—|
|`part` |TEXT|是|—|
|`day` |TEXT|是|—|
|`phase` |TEXT|是|—|
|`serial` |TEXT|是|—|
|`reason` |TEXT|是|—|
|`actor` |INTEGER|是|—|
|`stamp` |TEXT|是|—|
|`revision` |INTEGER|是|1|
|`void` |INTEGER|是|0|

## device_downtime

|字段|类型|非空约束|默认值|
|---|---|---|---|
|`id` *|INTEGER|—|—|
|`site_id` |INTEGER|是|—|
|`scene` |TEXT|是|—|
|`device` |TEXT|是|—|
|`label` |TEXT|是|—|
|`kind` |TEXT|是|—|
|`start` |TEXT|是|—|
|`end` |TEXT|—|—|
|`reason` |TEXT|是|—|
|`actor` |INTEGER|是|—|
|`stamp` |TEXT|是|—|
|`restored_by` |INTEGER|—|—|
|`restored_at` |TEXT|—|—|
|`restore_reason` |TEXT|—|—|
|`void_by` |INTEGER|—|—|
|`void_at` |TEXT|—|—|
|`void_reason` |TEXT|—|—|
|`revision` |INTEGER|是|1|

## device_imports

|字段|类型|非空约束|默认值|
|---|---|---|---|
|`site_id` |INTEGER|—|—|
|`batch_id` *|INTEGER|—|—|
|`day` *|TEXT|—|—|
|`device` *|TEXT|—|—|
|`uploaded` |TEXT|—|—|
|`strict` |TEXT|—|—|
|`ignored` |TEXT|—|—|
|`pending` |INTEGER|—|—|

## devices

|字段|类型|非空约束|默认值|
|---|---|---|---|
|`id` *|INTEGER|—|—|
|`site_id` |INTEGER|是|—|
|`name` |TEXT|是|—|
|`status` |TEXT|是|'运行'|
|`scenarios` |TEXT|是|''|

## documents

|字段|类型|非空约束|默认值|
|---|---|---|---|
|`id` *|INTEGER|—|—|
|`site_id` |INTEGER|—|—|
|`category` |TEXT|—|—|
|`title` |TEXT|—|—|
|`body` |TEXT|—|—|
|`link` |TEXT|—|—|
|`attachment` |TEXT|—|—|
|`course` |INTEGER|—|—|
|`public` |INTEGER|—|—|
|`stamp` |TEXT|—|—|
|`actor` |INTEGER|—|—|
|`visibility` |TEXT|—|—|

## equipment_commissions

|字段|类型|非空约束|默认值|
|---|---|---|---|
|`device_id` *|INTEGER|—|—|
|`day` |TEXT|是|—|

## equipment_kits

|字段|类型|非空约束|默认值|
|---|---|---|---|
|`site_id` *|INTEGER|是|—|
|`scene` *|TEXT|是|—|
|`number` *|TEXT|是|—|
|`parts` |TEXT|是|—|
|`revision` |INTEGER|是|—|
|`updated` |TEXT|是|—|

## equipment_log

|字段|类型|非空约束|默认值|
|---|---|---|---|
|`id` *|INTEGER|—|—|
|`site_id` |INTEGER|是|—|
|`scene` |TEXT|是|—|
|`number` |TEXT|是|—|
|`device` |TEXT|是|—|
|`name` |TEXT|是|—|
|`component` |TEXT|是|—|
|`action` |TEXT|是|—|
|`reason` |TEXT|是|—|
|`before` |TEXT|是|—|
|`after` |TEXT|是|—|
|`actor` |INTEGER|是|—|
|`stamp` |TEXT|是|—|
|`revision` |INTEGER|是|—|

## events

|字段|类型|非空约束|默认值|
|---|---|---|---|
|`id` *|INTEGER|—|—|
|`site_id` |INTEGER|是|—|
|`device_id` |INTEGER|是|—|
|`day` |TEXT|是|—|
|`event_type` |TEXT|是|—|
|`timestamp` |TEXT|是|—|
|`session_id` |TEXT|是|—|
|`component_id` |TEXT|—|—|
|`error_code` |TEXT|—|—|
|`metadata` |TEXT|是|—|
|`task_id` |INTEGER|—|—|
|`user_id` |INTEGER|—|—|
|`event_id` |TEXT|是|—|

## exams

|字段|类型|非空约束|默认值|
|---|---|---|---|
|`id` *|INTEGER|—|—|
|`site_id` |INTEGER|—|—|
|`user_id` |INTEGER|—|—|
|`stamp` |TEXT|—|—|
|`paper` |TEXT|—|—|
|`answers` |TEXT|—|—|
|`score` |REAL|—|—|
|`passed` |INTEGER|—|—|

## feedback

|字段|类型|非空约束|默认值|
|---|---|---|---|
|`id` *|INTEGER|—|—|
|`site_id` |INTEGER|—|—|
|`user_id` |INTEGER|—|—|
|`anonymous` |INTEGER|—|—|
|`category` |TEXT|—|—|
|`body` |TEXT|—|—|
|`attachment` |TEXT|—|—|
|`stamp` |TEXT|—|—|
|`status` |TEXT|—|—|
|`owner` |INTEGER|—|—|
|`result` |TEXT|—|—|

## field_edits

|字段|类型|非空约束|默认值|
|---|---|---|---|
|`id` *|INTEGER|—|—|
|`site_id` |INTEGER|—|—|
|`account` |TEXT|是|—|
|`day` |TEXT|是|—|
|`segments` |TEXT|—|—|
|`actor` |INTEGER|—|—|
|`stamp` |TEXT|是|—|

## field_links

|字段|类型|非空约束|默认值|
|---|---|---|---|
|`site_id` *|INTEGER|—|—|
|`account` *|TEXT|是|—|
|`user_id` |INTEGER|—|—|

## field_notes

|字段|类型|非空约束|默认值|
|---|---|---|---|
|`site_id` *|INTEGER|是|—|
|`scene` *|TEXT|是|—|
|`account` *|TEXT|是|—|
|`name` *|TEXT|是|—|
|`body` |TEXT|是|—|
|`revision` |INTEGER|是|—|
|`actor` |INTEGER|是|—|
|`stamp` |TEXT|是|—|

## field_sources

|字段|类型|非空约束|默认值|
|---|---|---|---|
|`id` *|INTEGER|—|—|
|`site_id` |INTEGER|—|—|
|`scene` |TEXT|是|—|
|`digest` |TEXT|是|—|
|`payload` |TEXT|是|—|
|`actor` |INTEGER|—|—|
|`stamp` |TEXT|是|—|

## files

|字段|类型|非空约束|默认值|
|---|---|---|---|
|`id` *|TEXT|—|—|
|`site_id` |INTEGER|—|—|
|`user_id` |INTEGER|—|—|
|`scope` |TEXT|—|—|
|`name` |TEXT|—|—|
|`content` |BLOB|—|—|

## glove_history

|字段|类型|非空约束|默认值|
|---|---|---|---|
|`id` *|INTEGER|—|—|
|`site_id` |INTEGER|是|—|
|`device_id` |INTEGER|是|—|
|`created_at` |TEXT|是|—|
|`actor` |INTEGER|是|—|
|`side` |TEXT|是|—|
|`old_id` |INTEGER|是|—|
|`new_id` |INTEGER|是|—|
|`cable` |INTEGER|是|—|
|`reason` |TEXT|是|—|
|`destination` |TEXT|是|—|
|`confirmed_by` |INTEGER|—|—|

## history

|字段|类型|非空约束|默认值|
|---|---|---|---|
|`id` *|INTEGER|—|—|
|`site_id` |INTEGER|—|—|
|`user_id` |INTEGER|—|—|
|`actor` |INTEGER|—|—|
|`stamp` |TEXT|—|—|
|`status` |TEXT|—|—|
|`reason` |TEXT|—|—|

## import_batches

|字段|类型|非空约束|默认值|
|---|---|---|---|
|`id` *|INTEGER|—|—|
|`site_id` |INTEGER|—|—|
|`filename` |TEXT|—|—|
|`digest` |TEXT|—|—|
|`original` |BLOB|—|—|
|`actor` |INTEGER|—|—|
|`created` |TEXT|—|—|
|`items` |INTEGER|—|—|
|`revoked` |TEXT|—|—|
|`source` |TEXT|—|—|

## import_entries

|字段|类型|非空约束|默认值|
|---|---|---|---|
|`batch_id` *|INTEGER|—|—|
|`site_id` |INTEGER|—|—|
|`user_id` *|INTEGER|—|—|
|`day` *|TEXT|—|—|
|`source` *|TEXT|—|—|
|`payload` |TEXT|—|—|

## inventory_checks

|字段|类型|非空约束|默认值|
|---|---|---|---|
|`id` *|INTEGER|—|—|
|`site_id` |INTEGER|是|—|
|`actor` |INTEGER|是|—|
|`category` |TEXT|是|—|
|`created_at` |TEXT|是|—|
|`expected` |TEXT|是|—|
|`scanned` |TEXT|是|—|
|`closed_at` |TEXT|—|—|
|`notes` |TEXT|是|—|

## maintenance

|字段|类型|非空约束|默认值|
|---|---|---|---|
|`id` *|INTEGER|—|—|
|`site_id` |INTEGER|是|—|
|`device_id` |INTEGER|是|—|
|`day` |TEXT|是|—|
|`start` |INTEGER|是|—|
|`end` |INTEGER|是|—|
|`reason` |TEXT|是|—|

## material_movements

|字段|类型|非空约束|默认值|
|---|---|---|---|
|`id` *|INTEGER|—|—|
|`site_id` |INTEGER|是|—|
|`material_id` |INTEGER|是|—|
|`actor` |INTEGER|是|—|
|`created_at` |TEXT|是|—|
|`action` |TEXT|是|—|
|`reason` |TEXT|是|—|
|`change` |INTEGER|是|—|
|`quantity` |INTEGER|是|—|
|`snapshot` |TEXT|是|—|

## materials

|字段|类型|非空约束|默认值|
|---|---|---|---|
|`id` *|INTEGER|—|—|
|`site_id` |INTEGER|是|—|
|`name` |TEXT|是|—|
|`spec` |TEXT|是|—|
|`unit` |TEXT|是|—|
|`quantity` |INTEGER|是|—|
|`location` |TEXT|是|—|
|`keeper` |TEXT|是|—|
|`notes` |TEXT|是|—|
|`revision` |INTEGER|是|—|
|`updated` |TEXT|是|—|

## notifications

|字段|类型|非空约束|默认值|
|---|---|---|---|
|`id` *|INTEGER|—|—|
|`site_id` |INTEGER|—|—|
|`user_id` |INTEGER|—|—|
|`stamp` |TEXT|—|—|
|`text` |TEXT|—|—|
|`seen` |INTEGER|—|0|

## payroll

|字段|类型|非空约束|默认值|
|---|---|---|---|
|`id` *|INTEGER|—|—|
|`site_id` |INTEGER|—|—|
|`user_id` |INTEGER|—|—|
|`day` |TEXT|—|—|
|`total` |TEXT|—|—|
|`plan_a` |TEXT|—|—|
|`plan_b` |TEXT|—|—|
|`base` |TEXT|—|—|
|`bonus` |TEXT|—|—|
|`performance` |TEXT|—|—|
|`version` |TEXT|—|—|
|`status` |TEXT|—|—|
|`snapshot` |TEXT|—|—|
|`extra` |TEXT|—|—|
|`updated` |TEXT|—|—|

## payroll_adjustments

|字段|类型|非空约束|默认值|
|---|---|---|---|
|`id` *|INTEGER|—|—|
|`site_id` |INTEGER|—|—|
|`payroll_id` |INTEGER|—|—|
|`actor` |INTEGER|—|—|
|`delta` |TEXT|—|—|
|`reason` |TEXT|—|—|
|`created` |TEXT|—|—|
|`settled` |TEXT|—|—|
|`stamp` |TEXT|—|—|

## payroll_history

|字段|类型|非空约束|默认值|
|---|---|---|---|
|`id` *|INTEGER|—|—|
|`site_id` |INTEGER|—|—|
|`payroll_id` |INTEGER|—|—|
|`snapshot` |TEXT|—|—|
|`created` |TEXT|—|—|

## payroll_rules

|字段|类型|非空约束|默认值|
|---|---|---|---|
|`id` *|INTEGER|—|—|
|`site_id` |INTEGER|—|—|
|`version` |TEXT|是|—|
|`since` |TEXT|是|—|
|`config` |TEXT|是|—|
|`author` |INTEGER|—|—|
|`created` |TEXT|—|—|

## payroll_settlements

|字段|类型|非空约束|默认值|
|---|---|---|---|
|`id` *|INTEGER|—|—|
|`site_id` |INTEGER|—|—|
|`payroll_id` |INTEGER|—|—|
|`actor` |INTEGER|—|—|
|`snapshot` |TEXT|—|—|
|`created` |TEXT|—|—|

## plan_days

|字段|类型|非空约束|默认值|
|---|---|---|---|
|`site_id` *|INTEGER|—|—|
|`day` *|TEXT|—|—|
|`start` |INTEGER|是|—|
|`end` |INTEGER|是|—|
|`templates` |TEXT|是|—|
|`deadline` |INTEGER|是|0|

## plan_offers

|字段|类型|非空约束|默认值|
|---|---|---|---|
|`request_id` *|INTEGER|—|—|
|`start` |INTEGER|是|—|
|`end` |INTEGER|是|—|

## plan_requests

|字段|类型|非空约束|默认值|
|---|---|---|---|
|`id` *|INTEGER|—|—|
|`site_id` |INTEGER|—|—|
|`user_id` |INTEGER|—|—|
|`shift_id` |INTEGER|—|—|
|`day` |TEXT|是|—|
|`kind` |TEXT|是|—|
|`reason` |TEXT|是|—|
|`status` |TEXT|—|'待处理'|
|`stamp` |TEXT|是|—|
|`response` |TEXT|—|—|
|`actor` |INTEGER|—|—|

## plan_runs

|字段|类型|非空约束|默认值|
|---|---|---|---|
|`id` *|INTEGER|—|—|
|`site_id` |INTEGER|—|—|
|`day` |TEXT|—|—|
|`mode` |TEXT|—|—|
|`stamp` |TEXT|—|—|
|`minutes` |INTEGER|—|—|
|`strict` |REAL|—|—|
|`cost` |REAL|—|—|
|`whole` |INTEGER|—|—|
|`proof` |TEXT|—|—|
|`snapshot` |TEXT|—|—|

## practical

|字段|类型|非空约束|默认值|
|---|---|---|---|
|`id` *|INTEGER|—|—|
|`user_id` |INTEGER|—|—|
|`actor` |INTEGER|—|—|
|`stamp` |TEXT|—|—|
|`checks` |TEXT|—|—|
|`passed` |INTEGER|—|—|
|`note` |TEXT|—|—|

## progress

|字段|类型|非空约束|默认值|
|---|---|---|---|
|`user_id` *|INTEGER|—|—|
|`course_id` *|INTEGER|—|—|
|`version` *|INTEGER|—|—|
|`seconds` |REAL|—|—|
|`started` |TEXT|—|—|
|`finished` |TEXT|—|—|

## projects

|字段|类型|非空约束|默认值|
|---|---|---|---|
|`id` *|INTEGER|—|—|
|`name` |TEXT|是|—|

## quality

|字段|类型|非空约束|默认值|
|---|---|---|---|
|`id` *|INTEGER|—|—|
|`site_id` |INTEGER|—|—|
|`user_id` |INTEGER|—|—|
|`day` |TEXT|—|—|
|`device_id` |INTEGER|—|—|
|`task_id` |INTEGER|—|—|
|`uploaded` |REAL|—|—|
|`recorded` |REAL|—|—|
|`strict` |REAL|—|—|
|`ignored` |REAL|—|—|
|`pending` |INTEGER|—|—|
|`reason` |TEXT|—|—|
|`line` |INTEGER|—|—|
|`batch_id` |INTEGER|—|—|
|`precise` |TEXT|是|—|

## questions

|字段|类型|非空约束|默认值|
|---|---|---|---|
|`id` *|INTEGER|—|—|
|`site_id` |INTEGER|—|—|
|`category` |TEXT|—|—|
|`type` |TEXT|—|—|
|`title` |TEXT|—|—|
|`options` |TEXT|—|—|
|`answer` |TEXT|—|—|
|`analysis` |TEXT|—|—|
|`critical` |INTEGER|—|—|
|`image` |TEXT|—|—|
|`active` |INTEGER|—|—|

## referrals

|字段|类型|非空约束|默认值|
|---|---|---|---|
|`user_id` *|INTEGER|—|—|
|`referrer` |INTEGER|—|—|
|`site_id` |INTEGER|—|—|
|`created` |TEXT|—|—|

## replies

|字段|类型|非空约束|默认值|
|---|---|---|---|
|`id` *|INTEGER|—|—|
|`ticket` |INTEGER|—|—|
|`actor` |INTEGER|—|—|
|`stamp` |TEXT|—|—|
|`status` |TEXT|—|—|
|`result` |TEXT|—|—|

## reports

|字段|类型|非空约束|默认值|
|---|---|---|---|
|`id` *|INTEGER|—|—|
|`site_id` |INTEGER|—|—|
|`kind` |TEXT|—|—|
|`start` |TEXT|—|—|
|`end` |TEXT|—|—|
|`title` |TEXT|—|—|
|`body` |TEXT|—|—|
|`snapshot` |TEXT|—|—|
|`stamp` |TEXT|—|—|
|`actor` |INTEGER|—|—|
|`link` |TEXT|—|—|

## rewards

|字段|类型|非空约束|默认值|
|---|---|---|---|
|`id` *|INTEGER|—|—|
|`site_id` |INTEGER|—|—|
|`user_id` |INTEGER|—|—|
|`newcomer` |INTEGER|—|—|
|`stage` |INTEGER|—|—|
|`day` |TEXT|—|—|
|`amount` |TEXT|—|—|
|`status` |TEXT|—|—|

## sessions

|字段|类型|非空约束|默认值|
|---|---|---|---|
|`token` *|TEXT|—|—|
|`user_id` |INTEGER|—|—|
|`expires` |INTEGER|—|—|

## settings

|字段|类型|非空约束|默认值|
|---|---|---|---|
|`site_id` *|INTEGER|—|—|
|`key` *|TEXT|—|—|
|`value` |TEXT|—|—|

## shifts

|字段|类型|非空约束|默认值|
|---|---|---|---|
|`id` *|INTEGER|—|—|
|`site_id` |INTEGER|—|—|
|`user_id` |INTEGER|—|—|
|`day` |TEXT|是|—|
|`start` |INTEGER|是|—|
|`end` |INTEGER|是|—|
|`device_id` |INTEGER|—|—|
|`task_id` |INTEGER|—|—|
|`kind` |TEXT|是|—|
|`status` |TEXT|是|'草稿'|
|`scarce` |INTEGER|是|0|
|`locked` |INTEGER|是|0|
|`material` |TEXT|是|''|
|`double_ok` |INTEGER|—|0|
|`confirmed` |TEXT|—|—|

## sites

|字段|类型|非空约束|默认值|
|---|---|---|---|
|`id` *|INTEGER|—|—|
|`project_id` |INTEGER|—|—|
|`name` |TEXT|是|—|

## task_assignments

|字段|类型|非空约束|默认值|
|---|---|---|---|
|`id` *|INTEGER|—|—|
|`site_id` |INTEGER|是|—|
|`task_id` |INTEGER|是|—|
|`user_id` |INTEGER|是|—|
|`device_id` |INTEGER|是|—|
|`actor` |INTEGER|是|—|
|`created_at` |TEXT|是|—|
|`message` |TEXT|是|—|

## task_dispatch

|字段|类型|非空约束|默认值|
|---|---|---|---|
|`id` *|INTEGER|—|—|
|`site_id` |INTEGER|是|—|
|`scene` |TEXT|是|—|
|`task_id` |TEXT|是|—|
|`task_name` |TEXT|是|—|
|`account` |TEXT|是|—|
|`person` |TEXT|是|—|
|`day` |TEXT|是|—|
|`shift` |TEXT|是|—|
|`note` |TEXT|是|—|
|`actor` |INTEGER|是|—|
|`stamp` |TEXT|是|—|
|`state` |TEXT|是|'已分配'|

## task_labels

|字段|类型|非空约束|默认值|
|---|---|---|---|
|`site_id` *|INTEGER|是|—|
|`scene` *|TEXT|是|—|
|`family` *|TEXT|是|—|
|`title` |TEXT|是|—|
|`scenario` |TEXT|是|—|
|`tags` |TEXT|是|—|

## tasks

|字段|类型|非空约束|默认值|
|---|---|---|---|
|`id` *|INTEGER|—|—|
|`site_id` |INTEGER|是|—|
|`name` |TEXT|是|—|
|`category` |TEXT|是|''|
|`description` |TEXT|是|''|
|`instructions` |TEXT|是|''|
|`target` |INTEGER|是|1|
|`target_hours` |REAL|是|0|
|`recorded_count` |INTEGER|是|0|
|`uploaded_count` |INTEGER|是|0|
|`accepted` |INTEGER|是|0|
|`rework` |INTEGER|是|0|
|`priority` |INTEGER|是|1|
|`deadline` |TEXT|是|''|
|`devices` |TEXT|是|''|
|`skill` |TEXT|是|''|
|`material` |TEXT|是|''|
|`difficulty` |REAL|是|1|
|`scenario` |TEXT|是|''|
|`status` |TEXT|是|'待分配'|

## users

|字段|类型|非空约束|默认值|
|---|---|---|---|
|`id` *|INTEGER|—|—|
|`site_id` |INTEGER|—|—|
|`username` |TEXT|是|—|
|`name` |TEXT|是|—|
|`password` |TEXT|是|—|
|`role` |TEXT|是|—|
|`status` |TEXT|是|—|
|`qualified` |INTEGER|—|0|
|`skills` |TEXT|—|''|
|`code` |TEXT|—|—|
|`mentor` |INTEGER|—|—|
|`created` |TEXT|是|—|
|`major` |TEXT|—|''|
|`grade` |TEXT|—|''|

## versions

|字段|类型|非空约束|默认值|
|---|---|---|---|
|`id` *|INTEGER|—|—|
|`site_id` |INTEGER|—|—|
|`kind` |TEXT|—|—|
|`target` |INTEGER|—|—|
|`actor` |INTEGER|—|—|
|`stamp` |TEXT|—|—|
|`snapshot` |TEXT|—|—|

## xdata_batches

|字段|类型|非空约束|默认值|
|---|---|---|---|
|`id` *|INTEGER|—|—|
|`site_id` |INTEGER|是|—|
|`source` |TEXT|是|—|
|`scene` |TEXT|是|—|
|`actor` |INTEGER|是|—|
|`created` |TEXT|是|—|
|`start` |TEXT|是|—|
|`end` |TEXT|是|—|
|`basis` |TEXT|是|—|
|`cutoff` |TEXT|—|—|
|`status` |TEXT|是|—|
|`error` |TEXT|—|—|
|`digest` |TEXT|—|—|
|`snapshot` |TEXT|—|—|
|`previous` |INTEGER|—|—|
|`reviewer` |INTEGER|—|—|
|`reviewed` |TEXT|—|—|
|`import_id` |INTEGER|—|—|
|`mapping` |TEXT|—|—|

## xdata_links

|字段|类型|非空约束|默认值|
|---|---|---|---|
|`id` *|INTEGER|—|—|
|`site_id` |INTEGER|—|—|
|`source` |TEXT|—|—|
|`scene` |TEXT|—|—|
|`kind` |TEXT|—|—|
|`external` |TEXT|—|—|
|`local_id` |INTEGER|—|—|
|`start` |TEXT|—|—|
|`end` |TEXT|—|—|
|`actor` |INTEGER|—|—|
|`created` |TEXT|—|—|
|`revoked` |TEXT|—|—|

## xdata_pages

|字段|类型|非空约束|默认值|
|---|---|---|---|
|`batch_id` *|INTEGER|—|—|
|`seq` *|INTEGER|—|—|
|`path` |TEXT|—|—|
|`params` |TEXT|—|—|
|`digest` |TEXT|—|—|
|`payload` |BLOB|—|—|
