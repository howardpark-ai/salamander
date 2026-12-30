// Names the page scripts use that no script declares, for the type check only (web/jsconfig.json). Nothing here is served.
// Each file publishes its object as window.Sala<Name>, and the Android app adds window.SalaAppBridge; their shapes are not typed.
interface Window {
  [name: `Sala${string}`]: any;
}

// Read by bare name in another file. A new published object used this way gets its line here.
declare var SalaAddress: any, SalaAnswerFrame: any, SalaAppLinks: any, SalaAttach: any, SalaAvatar: any, SalaBoardFragment: any;
declare var SalaBoardOpen: any, SalaLive: any, SalaLoginCard: any, SalaPush: any, SalaQuestionCard: any, SalaQuote: any;
declare var SalaSignin: any, SalaThreadLayer: any, SalaUsageCard: any, SalaUserLists: any, SalaV3Advanced: any, SalaV3Item: any;
declare var SalaV3Menu: any, SalaV3Profile: any, SalaV3Rail: any, SalaV3Waits: any, SalaWaiting: any, SalaRailTip: any;

// Set by an inline script in index.html, which neither tool reads (eslint.config.mjs lists them too).
declare var SalaEarly: any, SalaFont: any;

// The vendored libraries (static/vendor/).
declare var cm6Composer: any, DOMPurify: any, marked: any, markedCjkFriendly: any;

// What static/address.js reads of a request beside fetch's own fields: `poll` comes round by itself and is never held, `waiting` says
// where "Opening" is shown while the request is kept.
interface RequestInit {
  poll?: boolean;
  waiting?: (on: boolean) => void;
}
