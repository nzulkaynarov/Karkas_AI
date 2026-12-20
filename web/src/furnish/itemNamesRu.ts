// Russian names of the editor's catalog items by catalog id (Pascal ships English names).
// The data is shared with the server (ведомость инженерии): catalog/item-names-ru.json.
import names from "./catalog/item-names-ru.json";

/** Russian names by catalog id; an id missing here keeps the English name. */
export const ITEM_NAMES_RU: Record<string, string> = names;
