import test from "node:test";
import assert from "node:assert/strict";
import { couleurTaux, couleurAbsorption, montant, entier, pourcent } from "./format.js";

test("Les valeurs absentes se distinguent des zéros", () => {
  for (const format of [montant, entier, pourcent]) {
    assert.equal(format(null), "—");
    assert.equal(format(undefined), "—");
  }
  assert.equal(montant(0), "0,00");
  assert.equal(entier(0), "0");
  assert.equal(pourcent(0), "0,00 %");
});

test("Les tableaux affichent les montants et les taux au format français", () => {
  assert.equal(montant(1234.567), "1\u202f234,57");
  assert.equal(pourcent(0.6582), "65,82 %");
  assert.equal(pourcent(0.6582, 0), "66 %");
});

test("RG7 applique les seuils de 30 %, 60 % et 95 %", () => {
  for (const couleur of [couleurTaux, couleurAbsorption]) {
    assert.equal(couleur(null), "secondary");
    assert.equal(couleur(0.2999), "taux-rouge");
    assert.equal(couleur(0.3), "taux-jaune");
    assert.equal(couleur(0.5999), "taux-jaune");
    assert.equal(couleur(0.6), "taux-bleu");
    assert.equal(couleur(0.95), "taux-bleu");
    assert.equal(couleur(0.9501), "taux-vert");
  }
});

test("Seule l’absorption signale en rouge un dépassement de 100 %", () => {
  assert.equal(couleurAbsorption(1), "taux-vert");
  assert.equal(couleurAbsorption(1.0001), "taux-rouge");
  assert.equal(couleurTaux(1.0001), "taux-vert");
});
