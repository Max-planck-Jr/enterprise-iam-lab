// Exercise the offline template with synthetic data and a minimal DOM.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
class Element {
  children = [];
  textContent = "";
  append(node) { this.children.push(node); }
  setAttribute(name, val) { this[name] = val; }
  replaceChildren() { this.children = []; }
}
const elements = {};
const get = key => elements[key] ??= new Element();
const document = {
  querySelector: get,
  querySelectorAll: key => {
    assert.equal(key, "button");
    return get("nav").children;
  },
  createElement: () => new Element()
};
const html = fs.readFileSync("secrets/ai-demo.html", "utf8");
vm.runInNewContext(html.split("<script>")[1].split("</script>")[0], {document});
const stats = () => get(".stats").children.map(card=>card.children[0].textContent);
function filter(index, expected) {
  get("select").selectedIndex = index;
  get("select").onchange();
  assert.equal(get("#items").children.length, expected);
}
assert.deepEqual(stats(), [3,1,4,1]);
const falconRows = () => get("#falcon").children.filter(node=>node.className==="row");
assert.equal(falconRows().length, 4);
assert.equal(falconRows()[1].children[0].textContent, "device-07");
assert.equal(falconRows()[3].children[0].textContent, "Local Files Server");
filter(0,5);
filter(1,4);
filter(2,3);
filter(3,2);
get("nav").children[1].onclick();
assert.deepEqual(stats(), [3,0,1,1]);
filter(1,1);
assert.equal(falconRows().length, 4);
get("nav").children[0].onclick();
assert.deepEqual(stats(), [3,1,4,1]);
console.log("Synthetic display, filters and before/after transitions passed.");
