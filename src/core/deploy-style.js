// Server deploy style: how the docker-ssh deploy swaps containers. One style runs on push per type.
//   simple  = one container, replaced in place   nginx = blue/green, nginx port   traefik = blue/green, Traefik labels
// "" = never chosen (installs from before this option): every deploy workflow stays as the template ships it.
import { PROJECT_TYPES, typeById } from "./project-types.js";

export const DEPLOY_STYLES = Object.freeze(["simple", "nginx", "traefik"]);
export const DEFAULT_DEPLOY_STYLE = "simple";

const STYLE_BY_SUFFIX = [["-NONSTOP-NGINX-CICD.yaml", "nginx"], ["-NONSTOP-TRAEFIK-CICD.yaml", "traefik"], ["-SIMPLE-CICD.yaml", "simple"]];
// The React single container deploy has no SIMPLE in its name
const REACT_SIMPLE_WORKFLOW = "PROJECT-REACT-CICD.yaml";

function styleOf(filename) {
  if (filename === REACT_SIMPLE_WORKFLOW) return "simple";
  return STYLE_BY_SUFFIX.find(([suffix]) => filename.endsWith(suffix))?.[1] ?? "";
}

// File name > { style, styles its type has }. null for anything that is not a server deploy
function deployWorkflowInfo(filename) {
  const style = styleOf(filename);
  const owner = style && PROJECT_TYPES.find((type) => type.deploy_trigger_workflows.includes(filename));
  return owner ? { style, available: owner.deploy_trigger_workflows.map(styleOf) } : null;
}

// Styles at least one of the types can use, in display order
export function deployStylesFor(types = []) {
  const files = types.flatMap((id) => typeById(id)?.deploy_trigger_workflows ?? []);
  return DEPLOY_STYLES.filter((style) => files.some((file) => styleOf(file) === style));
}

// Nothing to choose without a server deploy or with a single style
export function hasDeployStyleChoice(types, deployTarget) {
  return deployTarget === "docker-ssh" && deployStylesFor(types).length > 1;
}

// true = the deploy that runs, false = another style, null = not a server deploy or no style chosen.
// A type without the chosen style (nginx for react) uses its single container deploy
export function isChosenDeploy(filename, style) {
  const info = style ? deployWorkflowInfo(filename) : null;
  if (!info) return null;
  return info.style === (info.available.includes(style) ? style : DEFAULT_DEPLOY_STYLE);
}

const ACTIVE_PUSH_RE = /^ {2}push:\n(?: {4}.*\n)+/m;
const COMMENTED_PUSH_RE = /^ {2}# push:\n(?: {2}# {3}.*\n)+/m;

// Runs on push as it is on disk
export function isPushActive(content) {
  return ACTIVE_PUSH_RE.test(String(content).replace(/\r\n/g, "\n"));
}

// Turns the push trigger on for the chosen style and off for the others
export function substituteDeployStyle(content, style, filename) {
  const isChosen = isChosenDeploy(filename, style);
  if (isChosen === null) return content;
  const isCrlf = content.includes("\r\n");
  const text = isCrlf ? content.replace(/\r\n/g, "\n") : content;
  const result = isChosen
    ? text.replace(COMMENTED_PUSH_RE, (block) => block.replace(/^ {2}# /gm, "  "))
    : text.replace(ACTIVE_PUSH_RE, (block) => block.replace(/^ {2}/gm, "  # "));
  return isCrlf ? result.replace(/\n/g, "\r\n") : result;
}
